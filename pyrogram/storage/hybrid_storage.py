#  Pyroblack - Telegram MTProto API Client Library for Python

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from .sqlite_storage import SQLiteStorage
from .storage import Storage

log = logging.getLogger(__name__)

_MISSING = object()
_SESSION_FIELDS = (
    "dc_id",
    "api_id",
    "test_mode",
    "auth_key",
    "date",
    "user_id",
    "is_bot",
    "server_address",
    "port",
)


class HybridStorage(Storage):
    """Local-first storage mirrored to a caller-supplied persistent backend.

    Reads are served by a local SQLite cache. Session authentication and update
    state writes are mirrored synchronously because losing them is not merely a
    cache miss. Peer and username writes are mirrored by a bounded background
    queue; when the queue is full the new cache-only write is dropped from the
    remote mirror and counted in ``dropped_backend_writes``.

    The backend only needs to implement the normal :class:`Storage` interface.
    It may be a remote database adapter supplied by an application. If it also
    provides ``iter_peers()`` yielding ``update_peers`` tuples, up to
    ``warm_peers`` rows are bulk-loaded when the hybrid store opens.
    """

    def __init__(
        self,
        name: str,
        backend: Storage,
        workdir: Path | str | None = None,
        cache_in_memory: bool = False,
        queue_size: int = 1024,
        warm_peers: int = 4096,
    ) -> None:
        super().__init__(name)
        self.backend = backend
        self.local = SQLiteStorage(
            name,
            workdir=Path(workdir or "."),
            in_memory=cache_in_memory,
        )
        self.queue_size = queue_size
        self.warm_peers = warm_peers
        self.dropped_backend_writes = 0
        self._queue: asyncio.Queue | None = None
        self._writer_task: asyncio.Task | None = None

    async def open(self):
        await self.backend.open()
        await self.local.open()

        for field in _SESSION_FIELDS:
            backend_accessor = getattr(self.backend, field, None)
            if backend_accessor is None:
                continue
            try:
                value = await backend_accessor()
            except Exception:
                continue
            if value is not None:
                await getattr(self.local, field)(value)

        iter_peers = getattr(self.backend, "iter_peers", None)
        if iter_peers is not None and self.warm_peers:
            rows = []
            async for row in iter_peers(limit=self.warm_peers):
                rows.append(row)
            if rows:
                await self.local.update_peers(rows)

        self._queue = asyncio.Queue(maxsize=self.queue_size)
        self._writer_task = asyncio.create_task(self._writer())
        return self

    async def save(self):
        await self.local.save()
        await self.backend.save()

    async def close(self):
        if self._writer_task is not None:
            try:
                if self._queue is not None:
                    await asyncio.wait_for(self._queue.join(), timeout=10)
            except asyncio.TimeoutError:
                log.warning("HybridStorage backend writer did not drain before close")
            self._writer_task.cancel()
            try:
                await self._writer_task
            except asyncio.CancelledError:
                pass
            self._writer_task = None

        await self.local.close()
        await self.backend.close()

    async def delete(self):
        await self.local.delete()
        await self.backend.delete()

    async def _writer(self):
        while True:
            operation, args = await self._queue.get()
            try:
                while True:
                    try:
                        await getattr(self.backend, operation)(*args)
                        break
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        log.warning("HybridStorage backend %s failed, retrying: %s", operation, e)
                        await asyncio.sleep(1)
            finally:
                self._queue.task_done()

    def _enqueue_cache_write(self, operation: str, *args) -> None:
        if self._queue is None:
            return
        try:
            self._queue.put_nowait((operation, args))
        except asyncio.QueueFull:
            self.dropped_backend_writes += 1
            log.warning("HybridStorage backend queue full; dropping %s mirror write", operation)

    async def update_peers(self, peers):
        result = await self.local.update_peers(peers)
        self._enqueue_cache_write("update_peers", peers)
        return result

    async def update_usernames(self, usernames):
        result = await self.local.update_usernames(usernames)
        self._enqueue_cache_write("update_usernames", usernames)
        return result

    async def update_state(self, update_state=_MISSING):
        result = await self.local.update_state(
            *(())
            if update_state is _MISSING
            else (update_state,)
        )
        if update_state is not _MISSING:
            await self.backend.update_state(update_state)
        return result

    async def get_peer_by_id(self, peer_id: int):
        return await self.local.get_peer_by_id(peer_id)

    async def get_peer_by_username(self, username: str):
        return await self.local.get_peer_by_username(username)

    async def get_peer_by_phone_number(self, phone_number: str):
        return await self.local.get_peer_by_phone_number(phone_number)

    async def _session_accessor(self, field: str, value: Any = _MISSING):
        local_accessor = getattr(self.local, field)
        if value is _MISSING:
            return await local_accessor()
        result = await local_accessor(value)
        backend_accessor = getattr(self.backend, field, None)
        if backend_accessor is not None:
            await backend_accessor(value)
        return result

    async def dc_id(self, value=_MISSING):
        return await self._session_accessor("dc_id", value)

    async def api_id(self, value=_MISSING):
        return await self._session_accessor("api_id", value)

    async def test_mode(self, value=_MISSING):
        return await self._session_accessor("test_mode", value)

    async def auth_key(self, value=_MISSING):
        return await self._session_accessor("auth_key", value)

    async def date(self, value=_MISSING):
        return await self._session_accessor("date", value)

    async def user_id(self, value=_MISSING):
        return await self._session_accessor("user_id", value)

    async def is_bot(self, value=_MISSING):
        return await self._session_accessor("is_bot", value)

    async def server_address(self, value=_MISSING):
        return await self._session_accessor("server_address", value)

    async def port(self, value=_MISSING):
        return await self._session_accessor("port", value)

    async def version(self, value=_MISSING):
        return await self.local.version(
            *(()) if value is _MISSING else (value,)
        )
