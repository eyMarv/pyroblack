Reliable Transfers and Client Lifecycles
========================================

pyroblack's transfer engine is designed around bounded queues, explicit task
ownership, adaptive flood control, and typed failures. This page shows the
supported lifecycle and memory-control patterns.

.. contents:: Contents
    :backlinks: none
    :depth: 1
    :local:

-----

Async lifecycle
---------------

Use ``asyncio.run()`` with ``async with Client`` in asyncio-native programs.
The context manager starts the client on entry and stops it on exit, including
when an exception is raised.

.. code-block:: python

    import asyncio

    from pyrogram import Client


    async def main():
        async with Client("my_account") as app:
            print(await app.get_me())


    asyncio.run(main())

Synchronous lifecycle
---------------------

``Client.run()`` remains available for handler-based applications that do not
manage their own event loop.

.. code-block:: python

    from pyrogram import Client, filters

    app = Client("my_account")


    @app.on_message(filters.private)
    async def hello(client, message):
        await message.reply("hello")


    app.run()

Multiple clients
----------------

Multiple ``Client`` objects may run in one process when they use different
session databases or in-memory sessions. Do not open the same on-disk session
concurrently in multiple processes: pyroblack detects this and raises
``pyrogram.errors.StorageLockConflictError`` instead of corrupting state.

.. code-block:: python

    import asyncio

    from pyrogram import Client


    async def main():
        async with Client("bot_one") as one, Client("bot_two") as two:
            print(await one.get_me(), await two.get_me())


    asyncio.run(main())

Cancelling transfers
--------------------

Downloads and uploads are ordinary asyncio operations. Wrap them in a task and
cancel the task; worker shutdown is bounded and partial output files are not
promoted to final filenames.

.. code-block:: python

    import asyncio

    async def download_with_timeout(app, message):
        task = asyncio.create_task(message.download(file_name="video.mp4"))
        try:
            return await asyncio.wait_for(task, timeout=30)
        except asyncio.TimeoutError:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            return None

Transfer and update ownership types
-----------------------------------

Large transfers and recovery state are explicit objects rather than anonymous
closures. ``pyrogram.transfers.UploadTransfer`` owns upload file reading, part
scheduling, worker shutdown, pacing and memory accounting;
``pyrogram.transfers.DownloadTransfer`` owns offset scheduling, lane workers,
ordered delivery, file-reference refresh and cancellation cleanup.
``pyrogram.media_pool.MediaPoolLease`` owns a transfer's demand on the
persistent media-session pool. ``pyrogram.tasks.BackgroundTasks`` keeps strong
references to detached tasks and consumes exceptions.
``pyrogram.update_state.UpdateStateMachine`` owns pts/qts/date/seq high-water
marks, accept-before-commit persistence, and too-long recovery. These types are
primarily internal seams for invariant testing and maintenance; application
code should continue using the stable ``Client`` APIs.

Progress metadata
-----------------

The historical ``progress(current, total, *args)`` callback contract is
unchanged. A callback that needs structured queue/DC/pacing metadata can opt in
by setting ``wants_transfer_metadata = True`` on the callable; it then receives
``progress(current, total, metadata, *args)``.

.. code-block:: python

    async def progress(current, total, metadata):
        print(current, total, metadata["transfer_type"], metadata["telemetry"])

    progress.wants_transfer_metadata = True

Memory budgeting
----------------

Downloads share a process-wide byte budget. Configure it once at startup with
the client constructor or directly:

.. code-block:: python

    from pyrogram import Client, set_download_budget

    set_download_budget(256 * 1024 * 1024)  # 256 MiB across all clients

    # Equivalent when passed to the first constructed client:
    app = Client("my_account", download_budget_bytes=256 * 1024 * 1024)

Chunk-count read-ahead is always bounded even when the byte budget is disabled.
The default is 64 chunks and can be tuned with ``PYROBLACK_MAX_READ_AHEAD``.
Upload pacing can be tuned with ``PYROBLACK_UPLOAD_RATE_USER``,
``PYROBLACK_UPLOAD_RATE_PREMIUM``, ``PYROBLACK_UPLOAD_RATE_BOT`` and their
corresponding ``*_CEILING`` variables. Premium accounts have a higher adaptive
ceiling, but no account type is unpaced.

Typed transfer failures
-----------------------

Transfer code raises precise subclasses of ``pyrogram.errors.TransferError``:
``PartialDownloadError``, ``DownloadWorkerError``, ``FloodExhaustedError``,
``TransferCancelledError``, ``InvalidFileSizeError``, and
``FileReferenceRefreshError``. They inherit from ``OSError`` for compatibility,
so existing broad exception handling keeps working while new code can handle
recoverable cases separately.

Hybrid and remote-backed storage
--------------------------------

``HybridStorage`` is a local-first storage engine intended for applications
that need a shared or remote backing store without paying network latency on
every peer lookup. Reads come from a local SQLite cache. Authentication and
update-state writes are mirrored synchronously because losing either can force
re-login or restart update-gap recovery; peer/username cache rows are mirrored
through a bounded background queue.

The backend may be any object implementing :class:`pyrogram.storage.Storage`.
Applications can therefore adapt Redis, SQL, or another service without
PyroBlack taking a hard dependency on those drivers. If the backend implements
``iter_peers(limit=...)``, rows are warmed into the local cache when opened.

If the mirror queue fills, cache-only peer mirror writes are dropped and counted
in ``dropped_backend_writes``. A hard kill can still lose writes that have not
drained; call ``close()`` during orderly shutdown.


Adaptive download concurrency
-----------------------------

Parallel downloads are deliberately congestion-aware. ``DOWNLOAD_POOL_SIZE``
defaults to the conservative bound of 8 and may be overridden with
``PYROBLACK_DOWNLOAD_POOL_SIZE``. The per-datacenter request gate reduces
concurrency on FloodWait, treats simultaneous FloodWait reports from parallel
workers as one congestion episode rather than compounding the reduction, and
increases again only after consecutive clean responses. Slow fixed-size chunk
requests suppress regrowth briefly but do not reduce parallelism by themselves:
their duration is throughput-dependent, so treating it as a standalone
congestion signal can collapse aggregate throughput instead of relieving it.
This keeps the client responsive to explicit Telegram backpressure instead of
turning large transfers into flood/retry feedback loops.


Real Telegram transfer measurements
-----------------------------------

Release validation measured end-to-end Telegram uploads and downloads rather
than local cryptographic primitive throughput. Random binary payloads were
uploaded to Saved Messages, downloaded back, compared by byte count and
SHA-256, and then removed together with their local payload files.

A premium user-account run on 2026-12-13 used Python 3.10.12 on a two-core
Linux x86_64 VM, TgCrypto, TCPAbridged, no proxy, DC 2, 512 KiB upload parts,
1 MiB download chunks, an eight-worker download pool, 64 read-ahead chunks, and
no explicit byte budget. This is one environment-specific measurement, not a
speed guarantee or a comparative claim.

.. list-table::
   :header-rows: 1

   * - Size
     - Upload
     - Download
     - Integrity
     - Download FloodWaits
   * - 1.5 GiB
     - 32.437 MiB/s in 47.353 s
     - 14.275 MiB/s in 107.604 s
     - exact SHA-256 match
     - 60 waits / 84 reported seconds
   * - 3.0 GiB
     - 32.022 MiB/s in 95.934 s
     - 13.104 MiB/s in 234.441 s
     - exact SHA-256 match
     - 199 waits / 269 reported seconds

No upload FloodWait, file-reference refresh, or worker failure occurred in this
run. Download FloodWait counts are per-worker reports, so simultaneous reports
can belong to the same server-side congestion episode even though the adaptive
gate coalesces them for concurrency reduction. The peak process RSS
observations were 190,004 KiB after the first size
and 216,788 KiB around the second size; ``ru_maxrss`` is a process lifetime
peak and includes benchmark harness work, so it is not a precise per-transfer
allocation measurement.

Crypto backend selection
------------------------

The ``auto`` crypto mode prefers ``TgCrypto-pyroblack`` and falls back to the
pure-Python implementation. ``PYROBLACK_CRYPTO_BACKEND`` can force
``tgcrypto``, ``warpcrypto``, or ``pyaes``. WarpCrypto remains opt-in: on the
benchmark VM it improved CTR and MTProto packing throughput but did not improve
IGE round-trip throughput versus TgCrypto, so PyroBlack does not silently
replace the established backend.
