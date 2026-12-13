Storage Engines
===============

Every time you login to Telegram, some personal piece of data are created and held by both parties (the client, pyroblack
and the server, Telegram). This session data is uniquely bound to your own account, indefinitely (until you logout or
decide to manually terminate it) and is used to authorize a client to execute API calls on behalf of your identity.

.. contents:: Contents
    :backlinks: none
    :depth: 1
    :local:

-----

Persisting Sessions
-------------------

In order to make a client reconnect successfully between restarts, that is, without having to start a new
authorization process from scratch each time, pyroblack needs to store the generated session data somewhere.

Different Storage Engines
-------------------------

pyroblack offers local **File Storage** and **Memory Storage** plus optional
remote/hybrid engines for deployments that need a shared backing store. These
engines are integrated in the framework and require minimal effort to set up.

File Storage
^^^^^^^^^^^^

This is the most common storage engine. It is implemented by using **SQLite**, which will store the session details.
The database will be saved to disk as a single portable file and is designed to efficiently store and retrieve
data whenever they are needed.

To use this type of engine, simply pass any name of your choice to the ``name`` parameter of the
:obj:`~pyrogram.Client` constructor, as usual:

.. code-block:: python

    from pyrogram import Client

    async with Client("my_account") as app:
        print(await app.get_me())

Once you successfully log in (either with a user or a bot identity), a session file will be created and saved to disk as
``my_account.session``. Any subsequent client restart will make pyroblack search for a file named that way and the
session database will be automatically loaded.

File sessions are protected by a fail-fast POSIX advisory lock (``.session.lock``)
so two processes cannot write the same database concurrently. On platforms
without POSIX locking, file-backed sessions fail with a clear error; use memory
or remote storage there rather than weakening the corruption guarantee.

Memory Storage
^^^^^^^^^^^^^^

In case you don't want to have any session file saved to disk, you can use an in-memory storage by passing True to the
``in_memory`` parameter of the :obj:`~pyrogram.Client` constructor:

.. code-block:: python

    from pyrogram import Client

    async with Client("my_account", in_memory=True) as app:
        print(await app.get_me())

This storage engine is still backed by SQLite, but the database exists purely in memory. This means that, once you stop
a client, the entire database is discarded and the session details used for logging in again will be lost forever.

Session Strings
---------------

In case you want to use an in-memory storage, but also want to keep access to the session you created, call
:meth:`~pyrogram.Client.export_session_string` anytime before stopping the client...

.. code-block:: python

    from pyrogram import Client

    async with Client("my_account", in_memory=True) as app:
        print(await app.export_session_string())

...and save the resulting string. You can use this string by passing it as Client argument the next time you want to
login using the same session; the storage used will still be in-memory:

.. code-block:: python

    from pyrogram import Client

    session_string = "...ZnUIFD8jsjXTb8g_vpxx48k1zkov9sapD-tzjz-S4WZv70M..."

    async with Client("my_account", session_string=session_string) as app:
        print(await app.get_me())

Session strings are useful when you want to run authorized pyroblack clients on platforms where their ephemeral
filesystems makes it harder for a file-based storage engine to properly work as intended.

If you're coming from Telethon or work with both libraries, you might as well want to use your session string of
the Telethon format in pyroblack. Here's an example on how to do it:

.. code-block:: python

    from pyrogram import Client

    session_string = "...i1B2u_Hf2FSQap3B3oTxuShH24gH3iPIYInUyA96xLJyLEY..."

    async with Client("my_account", session_string=session_string, is_telethon_string=True) as app:
        print(await app.get_me())

And as you can see, it's working perfectly fine, removing just another barrier between the libraries.


Redis storage
-------------

``RedisStorage`` keeps the session hash, peer cache, usernames, and update
state in Redis. Install the optional driver with ``pip install
"pyroblack[redis]"`` or pass an existing ``redis.asyncio`` client:

.. code-block:: python

    from pyrogram import Client
    from pyrogram.storage import RedisStorage

    storage = RedisStorage("my_account", connection="redis://localhost:6379/0")

    async with Client("my_account", storage_engine=storage) as app:
        print(await app.get_me())

Use a Redis instance with ``maxmemory-policy noeviction`` for session keys. An
evicted peer row is only a cache miss; an evicted session hash is a lost login.

MongoDB storage
---------------

``MongoStorage`` keeps the same session state in MongoDB. Install the optional
driver with ``pip install "pyroblack[mongo]"`` or pass an existing Motor or
async PyMongo client:

.. code-block:: python

    from pyrogram import Client
    from pyrogram.storage import MongoStorage

    storage = MongoStorage(
        "my_account",
        connection="mongodb://localhost:27017",
        database="pyroblack",
    )

    async with Client("my_account", storage_engine=storage) as app:
        print(await app.get_me())

Remote engines cache session attributes and peer rows in memory so routine
lookups do not pay a network round trip. Writes still reach the backing store.
Both engines implement ``export_peers``/``iter_peers`` so they can be used as
warming backends for ``HybridStorage``.

Hybrid remote-backed storage
----------------------------

``HybridStorage`` is a local-first storage engine for applications that need a
shared or remote backing store without paying network latency on every peer
lookup. Reads come from a local SQLite cache. Authentication and update-state
writes are mirrored synchronously because losing either can force re-login or
restart update-gap recovery; peer and username cache rows are mirrored through
a bounded background queue.

The backend may be ``RedisStorage``, ``MongoStorage``, or any object implementing
:class:`pyrogram.storage.Storage`; applications can also adapt SQL or another
service without PyroBlack depending on those drivers. If the backend implements ``iter_peers(limit=...)``,
rows are warmed into the local cache when opened.

If the mirror queue fills, cache-only peer mirror writes are dropped and counted
in ``dropped_backend_writes``. A hard kill can still lose writes that have not
drained; call ``close()`` during orderly shutdown.
