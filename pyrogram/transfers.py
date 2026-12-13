#  Pyroblack - Telegram MTProto API Client Library for Python
#  Copyright (C) 2017-2024 Dan <https://github.com/delivrance>
#  Copyright (C) 2024-present eyMarv <https://github.com/eyMarv>
#  Maintainer: irisXDR <https://github.com/irisXDR>
#
#  This file is part of Pyroblack.
#
#  Pyroblack is free software: you can redistribute it and/or modify
#  it under the terms of the GNU Lesser General Public License as published
#  by the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Pyroblack is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU Lesser General Public License for more details.
#
#  Pyroblack is a continuation fork of Pyrogram <https://github.com/pyrogram/pyrogram>
#
#  You should have received a copy of the GNU Lesser General Public License
#  along with Pyroblack.  If not, see <http://www.gnu.org/licenses/>.

from __future__ import annotations

import asyncio
import contextlib
import functools
import inspect
import io
import logging
import math
import os
import sys
import time
from collections.abc import AsyncGenerator
from hashlib import md5
from typing import BinaryIO, Callable

import pyrogram
from pyrogram import StopTransmission, raw, utils
from pyrogram.crypto import aes
from pyrogram.errors import (
    CDNFileHashMismatch,
    DownloadWorkerError,
    FileReferenceExpired,
    FileReferenceRefreshError,
    FloodExhaustedError,
    FloodPremiumWait,
    FloodWait,
    Flood,
    RPCError,
    VolumeLocNotFound,
)
from pyrogram.file_id import FileId
from pyrogram.session import Session
from pyrogram.streaming import (
    ReadAhead,
    get_download_budget,
    transfer_budget,
)

log = logging.getLogger(__name__)


class DownloadTransfer:
    """Explicit owner of one download transfer's scheduler and worker state.

    The object binds the immutable request parameters at construction and the
    stream method owns offset scheduling, lane workers, ordered delivery,
    memory reservations, file-reference refresh, cancellation cleanup, and
    completion validation for that transfer.
    """

    def __init__(
        self,
        client,
        file_id: FileId,
        file_size: int = 0,
        limit: int = 0,
        offset: int = 0,
        progress: Callable | None = None,
        progress_args: tuple = (),
        chunk_size: int = 1024 * 1024,
        aux_sources: list | None = None,
    ) -> None:
        self.client = client
        self.file_id = file_id
        self.file_size = file_size
        self.limit = limit
        self.offset = offset
        self.progress = progress
        self.progress_args = progress_args
        self.chunk_size = chunk_size
        self.aux_sources = aux_sources

    async def stream(self) -> AsyncGenerator[bytes, None]:
        file_id = self.file_id
        file_size = self.file_size
        limit = self.limit
        offset = self.offset
        progress = self.progress
        progress_args = self.progress_args
        chunk_size = self.chunk_size
        aux_sources = self.aux_sources
        client = self.client

        if (
            chunk_size <= 0
            or chunk_size > 1024 * 1024
            or chunk_size % 4096 != 0
        ):
            msg = "chunk_size must be a multiple of 4096 within (0, 1 MiB]"
            raise ValueError(msg)

        async with client.get_file_semaphore:
            location = client._file_location(file_id)

            current = 0
            initial_offset_bytes = abs(offset) * chunk_size
            if limit:
                total = abs(limit)
            elif file_size > 0:
                total = max(
                    0,
                    math.ceil((file_size - initial_offset_bytes) / chunk_size),
                )
            else:
                total = (1 << 31) - 1
            offset_bytes = initial_offset_bytes
            _last_progress_time = 0.0

            dc_id = file_id.dc_id

            async def _report_progress(sent: int, total_size: int) -> None:
                if not progress:
                    return
                nonlocal _last_progress_time
                now = time.monotonic()
                is_final = bool(total_size) and sent >= total_size
                if not is_final and now - _last_progress_time < 0.1:
                    return
                _last_progress_time = now

                async def report() -> None:
                    try:
                        metadata = {
                            "transfer_type": "download",
                            "bytes_transferred": sent,
                            "total_size": total_size,
                            "chunk_size": chunk_size,
                            "dc_id": dc_id,
                            "telemetry": dict(client._download_telemetry),
                        }
                        args = (
                            (sent, total_size, metadata, *progress_args)
                            if getattr(progress, "wants_transfer_metadata", False)
                            else (sent, total_size, *progress_args)
                        )
                        if inspect.iscoroutinefunction(progress):
                            await progress(*args)
                        else:
                            await client.loop.run_in_executor(
                                client.executor,
                                functools.partial(progress, *args),
                            )
                    except Exception as e:
                        log.warning("Download progress callback error: %s", e)

                if is_final:
                    await report()
                else:
                    utils.run_in_background(report(), client.loop)

            # In-flight accounting: every GetFile response materializes a
            # full chunk in RAM, so reservations (chunk_size each) are taken
            # from the process-wide budget before fetching and returned once
            # the chunk leaves our hands. `held` tracks outstanding
            # reservations so the finally below can always balance the books.
            budget = get_download_budget()
            held = [0]
            # Chunk-count read-ahead is mandatory even when the process-wide
            # byte budget is disabled. Without this, parallel workers can
            # buffer an entire multi-GiB file when the consumer is slow.
            buffer_slots = ReadAhead(transfer_budget(client.MAX_READ_AHEAD_CHUNKS))

            async def _acq(n: int) -> None:
                await budget.acquire(n)
                held[0] += n

            async def _rel(n: int) -> None:
                # Release first, decrement after: a cancel between the two
                # can only over-count `held` (the outer finally then
                # releases a little extra) rather than leak a reservation.
                try:
                    await budget.release(n)
                finally:
                    held[0] -= n

            async def _acq_slot(off: int) -> bool:
                """Reserve one ordered-readahead slot for ``off``.

                Uses the same head-of-line bypass as the byte budget: if
                out-of-order chunks occupy every slot, the worker fetching the
                offset the consumer currently needs must still proceed.
                """
                while off != offset_bytes:
                    try:
                        await asyncio.wait_for(buffer_slots.acquire(), timeout=0.25)
                    except asyncio.TimeoutError:
                        continue
                    return True
                return False

            async def _acq_chunk(off: int, n: int) -> bool:
                """Reserve ``n`` budget bytes for fetching ``off``.

                Returns False without reserving when ``off`` is the chunk
                the consumer is currently waiting for — the head-of-line
                bypass. Without it, a full budget held by out-of-order
                buffered chunks starves the one fetch that can unblock
                the stream: guaranteed deadlock. Re-checked continuously
                while waiting (an offset may *become* needed mid-wait).
                """
                while off != offset_bytes:
                    try:
                        await asyncio.wait_for(
                            budget.acquire(n), timeout=0.25
                        )
                    except asyncio.TimeoutError:
                        continue
                    held[0] += n
                    return True
                return False

            pool_leases = contextlib.AsyncExitStack()
            first_lease = client._media_pool(dc_id, 1)
            first_lease_open = False

            try:
                # Reuse the persistent media pool (same pool as uploads) so a
                # download doesn't pay a full TCP+auth handshake every time.
                first_pool_task = await first_lease.__aenter__()
                first_lease_open = True
                pool = await first_pool_task
                session = pool[0]

                await _acq(chunk_size)
                try:
                    r = await session.invoke(
                        raw.functions.upload.GetFile(
                            location=location,
                            offset=offset_bytes,
                            limit=chunk_size,
                        ),
                        sleep_threshold=30,
                    )
                except FileReferenceExpired:
                    stale_reference = file_id.file_reference
                    if not await client._refresh_file_reference(
                        file_id, stale_reference
                    ):
                        raise FileReferenceRefreshError(
                            "file reference expired and no source-message refresh context succeeded"
                        ) from None
                    client._download_telemetry["file_reference_refreshes"] += 1
                    location = client._file_location(file_id)
                    r = await session.invoke(
                        raw.functions.upload.GetFile(
                            location=location,
                            offset=offset_bytes,
                            limit=chunk_size,
                        ),
                        sleep_threshold=30,
                    )

                if isinstance(r, raw.types.upload.File):
                    first_chunk = r.bytes
                    client._download_telemetry["fetched_chunks"] += 1
                    client._download_telemetry["yielded_chunks"] += 1
                    yield first_chunk
                    await _rel(chunk_size)
                    current += 1
                    offset_bytes += chunk_size
                    await _report_progress(
                        min(offset_bytes, file_size)
                        if file_size != 0
                        else offset_bytes,
                        file_size,
                    )

                    if (
                        not first_chunk
                        or len(first_chunk) < chunk_size
                        or current >= total
                    ):
                        return

                    # Sequential fallback when file size is unknown (streaming
                    # callers / photos without a size field).
                    if file_size <= 0:
                        while current < total:
                            await _acq(chunk_size)
                            r = await session.invoke(
                                raw.functions.upload.GetFile(
                                    location=location,
                                    offset=offset_bytes,
                                    limit=chunk_size,
                                ),
                                sleep_threshold=30,
                            )
                            if not isinstance(r, raw.types.upload.File):
                                msg = f"unexpected {type(r).__name__}"
                                raise TypeError(msg)
                            chunk = r.bytes
                            if not chunk:
                                return
                            client._download_telemetry["fetched_chunks"] += 1
                            client._download_telemetry["yielded_chunks"] += 1
                            yield chunk
                            await _rel(chunk_size)
                            current += 1
                            offset_bytes += chunk_size
                            await _report_progress(
                                min(offset_bytes, file_size)
                                if file_size != 0
                                else offset_bytes,
                                file_size,
                            )
                            if len(chunk) < chunk_size or current >= total:
                                return
                        return

                    # Parallel download (aria2c-style work queue) using the
                    # media-session pool. Ported from wzgram — this is the
                    # download-side twin of the persistent upload pool.
                    n_parallel = min(
                        client.DOWNLOAD_POOL_SIZE,
                        math.ceil((file_size - offset_bytes) / chunk_size) or 1,
                    )

                    # Source lanes: (client, decoded FileId). Extra lanes
                    # spread the GetFile load across bot accounts — each
                    # lane's FileId carries *its own* file_reference
                    # (references are per-session on Telegram's side, so
                    # the caller resolves one per aux client upstream).
                    lane_fids: list = [(client, file_id)]
                    for aux_client, aux_fid in aux_sources or []:
                        if aux_client is None or aux_client is client:
                            continue
                        try:
                            if isinstance(aux_fid, str):
                                aux_fid = FileId.decode(aux_fid)
                            if (
                                getattr(aux_fid, "file_unique_id", None)
                                != getattr(file_id, "file_unique_id", None)
                            ):
                                msg = "file_unique_id mismatch"
                                raise ValueError(msg)
                            lane_fids.append((aux_client, aux_fid))
                        except Exception as e:
                            log.warning(
                                "Skipping aux download lane "
                                f"{getattr(aux_client, 'name', '?')}: {e}"
                            )

                    # The first-chunk probe lease is only needed until the
                    # parallel lane leases below exist. Closing it here avoids
                    # counting one permanent extra demand slot for the rest of
                    # a multi-gibibyte transfer.
                    if first_lease_open:
                        await first_lease.__aexit__(None, None, None)
                        first_lease_open = False

                    n_lanes = len(lane_fids)
                    per_lane = max(1, math.ceil(n_parallel / n_lanes))
                    lanes = []
                    for lane_client, lane_fid in lane_fids:
                        lane_pool_task = await pool_leases.enter_async_context(
                            lane_client._media_pool(lane_fid.dc_id, per_lane)
                        )
                        lane_pool = await lane_pool_task
                        lanes.append(
                            (
                                lane_client._file_location(lane_fid),
                                lane_pool,
                                lane_client._get_request_gate(
                                    lane_fid.dc_id, per_lane
                                ),
                                lane_client,
                                lane_fid,
                            )
                        )

                    work = asyncio.Queue()
                    chunks_needed = min(
                        total - current,
                        math.ceil((file_size - offset_bytes) / chunk_size),
                    )
                    for i in range(chunks_needed):
                        work.put_nowait(offset_bytes + i * chunk_size)

                    received = {}
                    data_ready = asyncio.Event()

                    async def _tracked_worker(i: int) -> None:
                        client._download_telemetry["active_workers"] += 1
                        try:
                            await _worker(i)
                        finally:
                            client._download_telemetry["active_workers"] -= 1

                    async def _worker(i: int) -> None:
                        lane_location, lane_pool, lane_gate, lane_client, lane_fid = (
                            lanes[i % n_lanes]
                        )
                        s = lane_pool[(i // n_lanes) % len(lane_pool)]
                        while True:
                            try:
                                off = work.get_nowait()
                            except asyncio.QueueEmpty:
                                return

                            chunk_data = None
                            slotted = await _acq_slot(off)
                            budgeted = await _acq_chunk(off, chunk_size)

                            async def _release_reservations() -> None:
                                nonlocal budgeted, slotted
                                if budgeted:
                                    await _rel(chunk_size)
                                    budgeted = False
                                if slotted:
                                    buffer_slots.release()
                                    slotted = False

                            try:
                                for attempt in range(5):
                                    flood_error = None
                                    reference_error = None
                                    flood = False
                                    pressure = False

                                    await lane_gate.acquire()
                                    try:
                                        t0 = time.monotonic()
                                        request_reference = lane_fid.file_reference
                                        rr = await s.invoke(
                                            raw.functions.upload.GetFile(
                                                location=lane_location,
                                                offset=off,
                                                limit=chunk_size,
                                            ),
                                            timeout=Session.MEDIA_WAIT_TIMEOUT,
                                            sleep_threshold=0,
                                        )
                                        if not isinstance(
                                            rr, raw.types.upload.File
                                        ):
                                            msg = f"unexpected {type(rr).__name__}"
                                            raise TypeError(msg)
                                        pressure = time.monotonic() - t0 > 1.5
                                    except (FloodWait, FloodPremiumWait) as e:
                                        flood = True
                                        flood_error = e
                                        client._download_telemetry["flood_waits"] += 1
                                        if isinstance(e.value, (int, float)):
                                            client._download_telemetry["flood_wait_seconds"] += e.value
                                    except FileReferenceExpired as e:
                                        reference_error = e
                                    finally:
                                        await lane_gate.release(
                                            flood=flood,
                                            pressure=pressure,
                                        )

                                    if reference_error is not None:
                                        refreshed = await lane_client._refresh_file_reference(
                                            lane_fid, request_reference
                                        )
                                        if refreshed:
                                            client._download_telemetry[
                                                "file_reference_refreshes"
                                            ] += 1
                                        if not refreshed or attempt == 4:
                                            raise FileReferenceRefreshError(
                                                f"file reference expired for download lane at offset {off}"
                                            ) from reference_error
                                        lane_location = lane_client._file_location(lane_fid)
                                        continue

                                    if flood_error is not None:
                                        if attempt == 4:
                                            raise FloodExhaustedError(
                                                f"GetFile remained flood-limited after 5 attempts at offset {off}"
                                            ) from flood_error

                                        wait = min(flood_error.value, 300)
                                        log.warning(
                                            f"[{client.name}] FloodWait {wait}s on "
                                            f"GetFile (offset {off}), retry "
                                            f"{attempt + 1}/4"
                                        )
                                        await _release_reservations()
                                        await asyncio.sleep(wait)
                                        slotted = await _acq_slot(off)
                                        budgeted = await _acq_chunk(
                                            off, chunk_size
                                        )
                                        continue

                                    chunk_data = rr.bytes
                                    break
                            except BaseException:
                                await _release_reservations()
                                raise

                            client._download_telemetry["fetched_chunks"] += 1
                            received[off] = (chunk_data, budgeted, slotted)
                            data_ready.set()

                            if len(chunk_data) < chunk_size:
                                return

                    tasks = []
                    for i in range(n_parallel):
                        task = asyncio.ensure_future(_tracked_worker(i))
                        task.add_done_callback(lambda _t: data_ready.set())
                        tasks.append(task)

                    try:
                        while current < total:
                            while offset_bytes not in received:
                                for t in tasks:
                                    if t.done():
                                        if t.cancelled():
                                            continue
                                        exc = t.exception()
                                        if exc and not isinstance(
                                            exc, asyncio.CancelledError
                                        ):
                                            client._download_telemetry["worker_failures"] += 1
                                            raise DownloadWorkerError(
                                                f"parallel download worker failed terminally: {exc}"
                                            ) from exc
                                if all(t.done() for t in tasks):
                                    raise DownloadWorkerError(
                                        "download workers stopped before "
                                        f"offset {offset_bytes} was delivered"
                                    )
                                await data_ready.wait()
                                data_ready.clear()

                            chunk, budgeted, slotted = received.pop(offset_bytes)
                            if budgeted:
                                await _rel(chunk_size)
                            if slotted:
                                buffer_slots.release()
                            client._download_telemetry["yielded_chunks"] += 1
                            yield chunk
                            current += 1
                            offset_bytes += chunk_size
                            await _report_progress(
                                min(offset_bytes, file_size)
                                if file_size != 0
                                else offset_bytes,
                                file_size,
                            )

                            if len(chunk) < chunk_size or current >= total:
                                return
                    finally:
                        for t in tasks:
                            if not t.done():
                                t.cancel()
                        if tasks:
                            with contextlib.suppress(asyncio.TimeoutError):
                                await asyncio.wait_for(
                                    asyncio.gather(*tasks, return_exceptions=True),
                                    timeout=10,
                                )
                        buffer_slots.release_all()

                elif isinstance(r, raw.types.upload.FileCdnRedirect):
                    cdn_session = Session(
                        client,
                        r.dc_id,
                        await client._get_cdn_auth_key(r.dc_id),
                        await client.storage.test_mode(),
                        is_media=True,
                        is_cdn=True,
                    )

                    try:
                        await cdn_session.start()
                        cdn_hashes = {}

                        while True:
                            await _acq(chunk_size)
                            r2 = await cdn_session.invoke(
                                raw.functions.upload.GetCdnFile(
                                    file_token=r.file_token,
                                    offset=offset_bytes,
                                    limit=chunk_size,
                                ),
                            )

                            if isinstance(r2, raw.types.upload.CdnFileReuploadNeeded):
                                try:
                                    await session.invoke(
                                        raw.functions.upload.ReuploadCdnFile(
                                            file_token=r.file_token,
                                            request_token=r2.request_token,
                                        ),
                                    )
                                except VolumeLocNotFound:
                                    break
                                else:
                                    continue

                            chunk = r2.bytes

                            # Offload CDN AES + hash verify to the crypto pool
                            # (wzgram pattern) so large CDN payloads don't block
                            # the event loop.
                            decrypted_chunk = await client.loop.run_in_executor(
                                pyrogram.crypto_executor,
                                aes.ctr256_decrypt,
                                chunk,
                                r.encryption_key,
                                bytearray(
                                    r.encryption_iv[:-4]
                                    + (offset_bytes // 16).to_bytes(4, "big"),
                                ),
                            )

                            # Hash sets are cumulative. Cache every returned
                            # block and fetch only when this chunk's starting
                            # offset is not already known.
                            if offset_bytes not in cdn_hashes:
                                hashes = await session.invoke(
                                    raw.functions.upload.GetCdnFileHashes(
                                        file_token=r.file_token,
                                        offset=offset_bytes,
                                    ),
                                )
                                for file_hash in hashes:
                                    cdn_hashes[file_hash.offset] = file_hash

                            def _check_all_hashes() -> None:
                                client._validate_cdn_chunk_hashes(
                                    decrypted_chunk,
                                    offset_bytes,
                                    cdn_hashes,
                                )

                            await client.loop.run_in_executor(
                                pyrogram.crypto_executor,
                                _check_all_hashes,
                            )

                            client._download_telemetry["fetched_chunks"] += 1
                            client._download_telemetry["yielded_chunks"] += 1
                            yield decrypted_chunk
                            await _rel(chunk_size)

                            current += 1
                            offset_bytes += chunk_size

                            await _report_progress(
                                min(offset_bytes, file_size)
                                if file_size != 0
                                else offset_bytes,
                                file_size,
                            )

                            if len(chunk) < chunk_size or current >= total:
                                break
                    except Exception:
                        raise
                    finally:
                        await cdn_session.stop()
            finally:
                if first_lease_open:
                    await first_lease.__aexit__(None, None, None)
                await pool_leases.aclose()

                # Balance any reservations still held — buffered chunks never
                # consumed, a fetch in flight at GeneratorExit, etc.
                if held[0] > 0:
                    with contextlib.suppress(Exception):
                        await budget.release(held[0])



PART_SIZE = 512 * 1024
# Upload workers run two in-flight parts per media session (wzgram model): each
# session is a dedicated TCP connection, and per-connection shaping — not CPU —
# is what bounds one link. Throughput scales with session count.
WORKERS_PER_SESSION = 2
POOL_SIZE = 20
MAX_RETRIES = 16
STALL_TIMEOUT = 900
READ_BUFFER = 4 * 1024 * 1024
MAX_BATCH = 4 * 1024 * 1024
PACER_BURST = 16


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


async def _stop_workers(
    queue: asyncio.Queue, workers: list, *, drain: bool = True
) -> list:
    """Retire upload workers with bounded graceful drain and cancellation."""
    if not drain:
        for t in workers:
            if not t.done():
                t.cancel()
        try:
            return await asyncio.wait_for(
                asyncio.gather(*workers, return_exceptions=True), timeout=3
            )
        except asyncio.TimeoutError:
            return [None for _ in workers]

    delivered = 0

    for _ in workers:
        if all(t.done() for t in workers):
            break

        try:
            await asyncio.wait_for(queue.put(None), timeout=5)
        except asyncio.TimeoutError:
            break

        delivered += 1

    if delivered < len(workers):
        for t in workers:
            if not t.done():
                t.cancel()

    gather = asyncio.gather(*workers, return_exceptions=True)
    try:
        return await asyncio.wait_for(gather, timeout=10)
    except asyncio.TimeoutError:
        for t in workers:
            if not t.done():
                t.cancel()
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(
                asyncio.gather(*workers, return_exceptions=True), timeout=2
            )
        return [
            t.exception() if t.done() and not t.cancelled() else None
            for t in workers
        ]


class UploadTransfer:
    """Explicit owner of one upload transfer's reader, scheduler and workers.

    The object binds the input file and progress callback at construction. Its
    run method owns media-pool leasing, part scheduling, prefetch/queue memory
    accounting, paced admission, worker shutdown, progress reporting and
    cancellation cleanup for exactly one transfer.
    """

    def __init__(
        self,
        client,
        path,
        file_id: int | None = None,
        file_part: int = 0,
        progress: Callable | None = None,
        progress_args: tuple = (),
    ) -> None:
        self.client = client
        self.path = path
        self.file_id = file_id
        self.file_part = file_part
        self.progress = progress
        self.progress_args = progress_args

    async def run(self):
        path = self.path
        file_id = self.file_id
        file_part = self.file_part
        progress = self.progress
        progress_args = self.progress_args
        client = self.client

        async with client.save_file_semaphore:
            if path is None:
                return None

            async def worker(session) -> None:
                client._upload_telemetry["active_workers"] += 1
                try:
                    await _worker_loop(session)
                finally:
                    client._upload_telemetry["active_workers"] -= 1

            async def _worker_loop(session) -> None:
                while True:
                    data = await queue.get()

                    if data is None:
                        return

                    try:
                        await _send_part(session, data)
                        _acked[0] += 1
                        client._upload_telemetry["acked_parts"] += 1
                        _pacer.on_success()
                    finally:
                        data = None
                        budget.release()

            async def _send_part(session, data) -> None:
                for attempt in range(MAX_RETRIES):
                    # Idempotent parts may be retried on another pooled lane.
                    # Rotate the primary lane first, then its healthy siblings;
                    # this avoids parking a part behind one restarting socket.
                    lanes = [session] + [s for s in pool if s is not session]
                    healthy = [
                        lane
                        for lane in lanes
                        if lane.is_started.is_set() and not lane._closed
                    ]
                    lane = (healthy or lanes)[attempt % len(healthy or lanes)]

                    try:
                        # MEDIA_WAIT_TIMEOUT gives a loaded lane room to answer;
                        # sleep_threshold=0 surfaces every FloodWait to the
                        # pacer instead of sleeping it away inside invoke.
                        if not await lane.invoke(
                            data,
                            timeout=Session.MEDIA_WAIT_TIMEOUT,
                            sleep_threshold=0,
                        ):
                            raise OSError("part not accepted by the server")
                        break
                    except StopTransmission:
                        raise
                    except (OSError, TimeoutError, RPCError, asyncio.TimeoutError) as e:
                        if (
                            isinstance(e, RPCError)
                            and not isinstance(e, Flood)
                            and not 500 <= (e.CODE or 0) < 600
                        ):
                            raise
                        if attempt == MAX_RETRIES - 1:
                            log.exception(
                                "Upload part failed after %d attempts",
                                MAX_RETRIES,
                            )
                            if isinstance(e, Flood):
                                raise FloodExhaustedError(
                                    f"upload part remained flood-limited after {MAX_RETRIES} attempts"
                                ) from e
                            raise
                        delay = min(2**attempt, 30)
                        if isinstance(e, Flood):
                            if isinstance(e.value, int):
                                delay = min(e.value, 300)
                            _pacer.on_flood()
                            client._upload_telemetry["flood_waits"] += 1
                            if isinstance(e.value, (int, float)):
                                client._upload_telemetry["flood_wait_seconds"] += e.value
                        log.warning(
                            "Retrying upload part (attempt %d/%d): %s",
                            attempt + 1,
                            MAX_RETRIES,
                            str(e)[:120],
                        )
                        await asyncio.sleep(delay)

            async def read_batch():
                batch_size = min(PART_SIZE * n_workers, MAX_BATCH)
                # Reserve one read-ahead slot per part-sized slice of the
                # prefetch before the bytes exist. The reservation is released
                # when the batch is consumed; queued parts keep their own
                # reservations until acknowledgement, so transient overlap is
                # deliberately conservative rather than unaccounted memory.
                reserved_slots = max(1, math.ceil(batch_size / PART_SIZE))
                for _ in range(reserved_slots):
                    await budget.acquire()

                data = await client.loop.run_in_executor(
                    client.executor,
                    fp.read,
                    batch_size,
                )
                used_slots = math.ceil(len(data) / PART_SIZE) if data else 0
                for _ in range(reserved_slots - used_slots):
                    budget.release()
                return data, used_slots

            part_size = PART_SIZE

            if isinstance(path, (str, os.PathLike)):
                fp = open(path, "rb", buffering=READ_BUFFER)
            elif isinstance(path, io.IOBase) and not isinstance(
                path,
                io.TextIOBase,
            ):
                fp = path
            else:
                msg = "Invalid file. Expected a file path as string or a binary (not text) file pointer"
                raise ValueError(
                    msg,
                )

            file_name = getattr(fp, "name", "file.jpg")

            fp.seek(0, os.SEEK_END)
            file_size = fp.tell()
            fp.seek(0)

            if file_size == 0:
                msg = "File size equals to 0 B"
                raise ValueError(msg)

            is_bot = bool(getattr(client.me, "is_bot", False))
            is_premium = bool(getattr(client.me, "is_premium", False))

            file_size_limit_mib = 4000 if is_premium else 2000

            if file_size > file_size_limit_mib * 1024 * 1024:
                msg = f"Can't upload files bigger than {file_size_limit_mib} MiB"
                raise ValueError(
                    msg,
                )

            file_total_parts = math.ceil(file_size / part_size)
            if file_part < 0 or file_part >= file_total_parts:
                msg = (
                    f"file_part must be in range 0..{file_total_parts - 1}, "
                    f"got {file_part}"
                )
                raise ValueError(msg)

            is_big = file_size > 10 * 1024 * 1024

            # Account-scaled pool sizing (wzgram): a session is a TCP
            # connection, and per-link shaping is what more sessions bypass.
            # Bots and free accounts also get an adaptive part-rate pacer —
            # hammering saveFilePart without one just earns FloodWaits, which
            # cost more throughput than the pacer does.
            pool_cap = max(1, math.ceil((file_total_parts - file_part) / 2))
            if is_bot:
                pool_size = min(
                    _env_int("PYROBLACK_UPLOAD_POOL_BOT", 8), POOL_SIZE, pool_cap
                )
            elif is_premium:
                pool_size = min(
                    _env_int("PYROBLACK_UPLOAD_POOL_PREMIUM", 14),
                    POOL_SIZE,
                    pool_cap,
                )
            else:
                pool_size = min(
                    _env_int("PYROBLACK_UPLOAD_POOL_USER", 12), POOL_SIZE, pool_cap
                )

            is_missing_part = file_id is not None
            file_id = file_id or client.rnd_id()
            md5_sum = md5() if not is_big and not is_missing_part else None

            # Reuse the persistent media-session pool instead of building and
            # tearing down sessions per file. This is the core stability +
            # throughput improvement: no per-upload reconnect / InitConnection.
            dc_id = await client.storage.dc_id()
            pool_lease = contextlib.AsyncExitStack()

            try:
                pool_task = await pool_lease.enter_async_context(
                    client._media_pool(dc_id, pool_size)
                )
                pool = await pool_task

                if not pool:
                    msg = f"No media session available for DC {dc_id}"
                    raise OSError(msg)

                _acked = [0]

                n_workers = len(pool) * WORKERS_PER_SESSION
                queue = asyncio.Queue(n_workers)
                budget = ReadAhead(client.read_ahead_slots)
                workers = [
                    client.loop.create_task(worker(pool[i % len(pool)]))
                    for i in range(n_workers)
                ]
            except BaseException:
                await pool_lease.aclose()
                raise

            next_batch_task = None
            _pacer = client._get_upload_pacer(
                dc_id,
                is_bot=is_bot,
                is_premium=is_premium,
            )
            # Every account type is admitted through the shared bucket. Premium
            # gets a higher configured rate/ceiling, not an unpaced bypass.
            _paced = True
            _stalled_since = 0.0
            _last_reported = -1

            async def _report(parts: int) -> None:
                nonlocal _last_reported

                if not progress or parts == _last_reported:
                    return

                _last_reported = parts

                metadata = {
                    "transfer_type": "upload",
                    "bytes_transferred": min(parts * part_size, file_size),
                    "total_size": file_size,
                    "part_size": part_size,
                    "parts_acknowledged": parts,
                    "total_parts": file_total_parts,
                    "queue_size": queue.qsize(),
                    "workers": len(workers),
                    "telemetry": dict(client._upload_telemetry),
                }
                args = (
                    (
                        min(parts * part_size, file_size),
                        file_size,
                        metadata,
                        *progress_args,
                    )
                    if getattr(progress, "wants_transfer_metadata", False)
                    else (min(parts * part_size, file_size), file_size, *progress_args)
                )
                func = functools.partial(progress, *args)

                try:
                    if inspect.iscoroutinefunction(progress):
                        await func()
                    else:
                        await client.loop.run_in_executor(client.executor, func)
                except StopTransmission:
                    raise
                except Exception as e:
                    log.warning(f"Upload progress callback error: {e}")

            try:
                fp.seek(part_size * file_part)
                next_batch_task = client.loop.create_task(read_batch())

                while True:
                    batch, batch_slots = await next_batch_task
                    next_batch_task = client.loop.create_task(read_batch())

                    if not batch:
                        next_batch_task.cancel()
                        if not is_big and not is_missing_part:
                            md5_sum = md5_sum.hexdigest()
                        break

                    async def _check_workers() -> None:
                        for t in workers:
                            # asking a cancelled task for its exception re-raises
                            if t.done() and not t.cancelled():
                                exc = t.exception()
                                if exc is not None:
                                    raise exc

                    await _check_workers()

                    for start in range(0, len(batch), part_size):
                        chunk = batch[start : start + part_size]

                        if is_big:
                            rpc = raw.functions.upload.SaveBigFilePart(
                                file_id=file_id,
                                file_part=file_part,
                                file_total_parts=file_total_parts,
                                bytes=chunk,
                            )
                        else:
                            rpc = raw.functions.upload.SaveFilePart(
                                file_id=file_id,
                                file_part=file_part,
                                bytes=chunk,
                            )

                        if _paced:
                            await _pacer.acquire()

                        await budget.acquire()

                        while True:
                            try:
                                await asyncio.wait_for(queue.put(rpc), timeout=30)
                                client._upload_telemetry["queued_parts"] += 1
                                _stalled_since = 0.0
                                break
                            except asyncio.TimeoutError:
                                await _check_workers()
                                _now = time.monotonic()
                                if _stalled_since == 0.0:
                                    _stalled_since = _now
                                    client._upload_telemetry["queue_full_events"] += 1
                                    log.warning(
                                        "Upload queue full: workers throttled (flood/connection churn), "
                                        "waiting up to %ss",
                                        STALL_TIMEOUT,
                                    )
                                else:
                                    # A server-directed FloodWait cooldown is
                                    # legitimate waiting, not a stuck worker.
                                    # Start the stall clock only after that
                                    # cooldown ends, while keeping a broad
                                    # absolute cap for pathological repeats.
                                    cooldown_end = _pacer.last_flood_at + 300
                                    stall_base = max(_stalled_since, cooldown_end)
                                    absolute = _now - _stalled_since
                                    if (
                                        _now - stall_base > STALL_TIMEOUT
                                        or absolute > STALL_TIMEOUT * 4
                                    ):
                                        msg = (
                                            "Upload stalled: no part completed for "
                                            f"{STALL_TIMEOUT}s outside flood cooldown "
                                            "(workers alive but not draining)"
                                        )
                                        raise TimeoutError(msg)
                                await asyncio.sleep(1)

                        if is_missing_part:
                            next_batch_task.cancel()
                            results = await _stop_workers(queue, workers)
                            for r in results:
                                if isinstance(r, BaseException) and not isinstance(
                                    r,
                                    asyncio.CancelledError,
                                ):
                                    raise r
                            return None

                        if not is_big and not is_missing_part:
                            md5_sum.update(chunk)

                        rpc = None
                        chunk = None
                        file_part += 1

                        # Report what the server actually acknowledged — queued
                        # parts aren't progress, and a stall the user can't see
                        # is how "100 MB/s, 0 parts delivered" happens.
                        await _report(_acked[0])

                    for _ in range(batch_slots):
                        budget.release()
                    batch = None

            except StopTransmission:
                raise
            except Exception as e:
                log.exception(e)
                raise
            else:
                results = await _stop_workers(queue, workers)

                for r in results:
                    if isinstance(r, BaseException) and not isinstance(
                        r,
                        asyncio.CancelledError,
                    ):
                        raise r

                await _report(file_total_parts)

                if is_big:
                    return raw.types.InputFileBig(
                        id=file_id,
                        parts=file_total_parts,
                        name=file_name,
                    )
                return raw.types.InputFile(
                    id=file_id,
                    parts=file_total_parts,
                    name=file_name,
                    md5_checksum=md5_sum,
                )
            finally:
                if next_batch_task is not None and not next_batch_task.done():
                    next_batch_task.cancel()

                # Drain workers so they finish queued parts, but DO NOT stop the
                # sessions — they live in the persistent pool for reuse.
                try:
                    await _stop_workers(
                        queue, workers, drain=sys.exc_info()[0] is None
                    )
                finally:
                    budget.release_all()
                    await pool_lease.aclose()

                    if isinstance(path, (str, os.PathLike)):
                        fp.close()
