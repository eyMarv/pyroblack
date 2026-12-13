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
import base64
import contextlib
import logging
import sqlite3
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

from pyrogram import raw, utils
from pyrogram.errors import StorageLockConflictError

from .storage import MISSING as _MISSING, Storage

log = logging.getLogger(__name__)

# language=SQLite
SCHEMA = """
CREATE TABLE sessions
(
    dc_id     INTEGER PRIMARY KEY,
    api_id    INTEGER,
    test_mode INTEGER,
    auth_key  BLOB,
    date      INTEGER NOT NULL,
    user_id   INTEGER,
    is_bot    INTEGER,
    server_address TEXT,
    port      INTEGER
);

CREATE TABLE peers
(
    id             INTEGER PRIMARY KEY,
    access_hash    INTEGER,
    type           INTEGER NOT NULL,
    phone_number   TEXT,
    last_update_on INTEGER NOT NULL DEFAULT (CAST(STRFTIME('%s', 'now') AS INTEGER))
);

CREATE TABLE usernames
(
    id       INTEGER,
    username TEXT,
    FOREIGN KEY (id) REFERENCES peers(id)
);

CREATE TABLE update_state
(
    id   INTEGER PRIMARY KEY,
    pts  INTEGER,
    qts  INTEGER,
    date INTEGER,
    seq  INTEGER
);

CREATE TABLE version
(
    number INTEGER PRIMARY KEY
);

CREATE INDEX IF NOT EXISTS idx_peers_id ON peers (id);
CREATE INDEX IF NOT EXISTS idx_peers_phone_number ON peers (phone_number);
CREATE INDEX IF NOT EXISTS idx_usernames_id ON usernames (id);
CREATE INDEX IF NOT EXISTS idx_usernames_username ON usernames (username);

CREATE TRIGGER trg_peers_last_update_on
    AFTER UPDATE
    ON peers
BEGIN
    UPDATE peers
    SET last_update_on = CAST(STRFTIME('%s', 'now') AS INTEGER)
    WHERE id = NEW.id;
END;
"""

# pyroblack <= 2.7.6 kept the usernames table in its own script so migrations
# could re-run it. It is folded into SCHEMA above now, but the name is still
# imported by third-party storage backends, so keep it as a standalone,
# idempotent script.
# language=SQLite
UNAME_SCHEMA = """
CREATE TABLE IF NOT EXISTS usernames
(
    id       INTEGER,
    username TEXT,
    FOREIGN KEY (id) REFERENCES peers(id)
);

CREATE INDEX IF NOT EXISTS idx_usernames_id ON usernames (id);
CREATE INDEX IF NOT EXISTS idx_usernames_username ON usernames (username);
"""


def get_input_peer(peer_id: int, access_hash: int, peer_type: str):
    if peer_type in ["user", "bot"]:
        return raw.types.InputPeerUser(
            user_id=peer_id,
            access_hash=access_hash,
        )

    if peer_type == "group":
        return raw.types.InputPeerChat(
            chat_id=-peer_id,
        )

    if peer_type in ["channel", "supergroup"]:
        return raw.types.InputPeerChannel(
            channel_id=utils.get_channel_id(peer_id),
            access_hash=access_hash,
        )

    msg = f"Invalid peer type: {peer_type}"
    raise ValueError(msg)


class SQLiteStorage(Storage):
    VERSION = 7
    USERNAME_TTL = 8 * 60 * 60
    FILE_EXTENSION = ".session"

    def __init__(
        self,
        name: str,
        # pyroblack <= 2.7.6 took only ``name`` here and resolved the directory
        # itself; ``workdir`` is defaulted so that call still binds. When it is
        # omitted the session file lands in the current working directory, which
        # is what the old MemoryStorage/FileStorage split effectively did.
        workdir: Path | None = None,
        session_string: str | None = None,
        is_telethon_string: bool | None = False,
        in_memory: bool | None = False,
        use_wal: bool | None = True,
    ) -> None:
        super().__init__(name)

        self._executor = None
        self._loop = None
        self._lock_file = None
        self.conn = None  # type: sqlite3.Connection | None
        self._cache_write_ops = []
        self._cache_flush_task = None
        self.CACHE_WRITE_BATCH_INTERVAL = 0.1

        self.session_string = (
            session_string.strip()
            if isinstance(session_string, str)
            else session_string
        )
        self.is_telethon_string = is_telethon_string
        self.in_memory = in_memory
        self.use_wal = use_wal

        if self.in_memory:
            self.database = ":memory:"
        else:
            self.database = Path(workdir or ".") / (self.name + self.FILE_EXTENSION)

    @property
    def executor(self):
        if self._executor is None:
            self._executor = ThreadPoolExecutor(1)
        return self._executor


    @property
    def loop(self):
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            if self._loop is None:
                self._loop = utils.get_event_loop()
            return self._loop

        if self._loop is running:
            return running

        if self._loop is not None and self._loop.is_running():
            msg = "Storage is bound to a different running event loop"
            raise RuntimeError(msg)

        self._loop = running
        return running

    def _vacuum(self) -> None:
        with self.conn:
            self.conn.execute("VACUUM")

    def _table_exists(self, name: str) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (name,),
            ).fetchone()
            is not None
        )

    def _column_names(self, table: str) -> list[str]:
        return [
            row[1]
            for row in self.conn.execute(f"PRAGMA table_info({table})").fetchall()
        ]

    def _migrate_usernames_table(self) -> None:
        """Ensure ``usernames`` uses the modern (peer_id, username) layout.

        pyroblack <= 2.7.2 stored usernames as::

            id TEXT PRIMARY KEY  -- username
            peer_id INTEGER

        while current code expects::

            id INTEGER           -- peer id
            username TEXT

        Also copies legacy ``peers.username`` values into the modern table.
        """
        if not self._table_exists("usernames"):
            self.conn.executescript(
                """
CREATE TABLE usernames
(
    id       INTEGER,
    username TEXT,
    FOREIGN KEY (id) REFERENCES peers(id)
);
CREATE INDEX IF NOT EXISTS idx_usernames_username ON usernames (username);
CREATE INDEX IF NOT EXISTS idx_usernames_id ON usernames (id);
""",
            )
        else:
            cols = set(self._column_names("usernames"))
            # Old pyroblack / pyrofork-era layout used username as PK and peer_id.
            if "peer_id" in cols and "username" not in cols:
                self.conn.executescript(
                    """
CREATE TABLE usernames_new
(
    id       INTEGER,
    username TEXT,
    FOREIGN KEY (id) REFERENCES peers(id)
);
INSERT OR IGNORE INTO usernames_new (id, username)
    SELECT peer_id, id FROM usernames
    WHERE peer_id IS NOT NULL AND id IS NOT NULL;
DROP TABLE usernames;
ALTER TABLE usernames_new RENAME TO usernames;
CREATE INDEX IF NOT EXISTS idx_usernames_username ON usernames (username);
CREATE INDEX IF NOT EXISTS idx_usernames_id ON usernames (id);
""",
                )

        # Legacy peers.username column (pyroblack 2.7.x SCHEMA)
        if self._table_exists("peers"):
            peer_cols = set(self._column_names("peers"))
            if "username" in peer_cols:
                self.conn.execute(
                    """
INSERT OR IGNORE INTO usernames (id, username)
SELECT id, username FROM peers
WHERE username IS NOT NULL AND TRIM(username) != ''
""",
                )

    def _update_from_one_impl(self) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM peers")

    def _update_from_two_impl(self) -> None:
        with self.conn:
            cols = set(self._column_names("sessions"))
            if "api_id" not in cols:
                self.conn.execute("ALTER TABLE sessions ADD api_id INTEGER")

    def _update_from_three_impl(self) -> None:
        # v3 -> v4: introduce modern usernames table
        with self.conn:
            self._migrate_usernames_table()
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_usernames_username ON usernames (username)",
            )

    def _update_from_four_impl(self) -> None:
        # v4 -> v5: introduce update_state.
        #
        # IMPORTANT: pyroblack 2.7.x shipped with VERSION=4 *and* already had
        # the update_state table in SCHEMA. Using plain CREATE TABLE crashed
        # with: sqlite3.OperationalError: table update_state already exists
        with self.conn:
            self.conn.executescript(
                """
CREATE TABLE IF NOT EXISTS update_state
(
    id   INTEGER PRIMARY KEY,
    pts  INTEGER,
    qts  INTEGER,
    date INTEGER,
    seq  INTEGER
);
""",
            )

    def _update_from_five_impl(self) -> None:
        with self.conn:
            # pyroblack 2.7.x sessions jump 4->5->6 without ever running the
            # v3 usernames migration, so re-run the usernames normalizer here.
            self._migrate_usernames_table()
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_usernames_id ON usernames (id)",
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_usernames_username ON usernames (username)",
            )

    def _update_from_six_impl(self) -> None:
        # v6 -> v7: persist the endpoint selected for the primary session.
        with self.conn:
            cols = set(self._column_names("sessions"))
            if "server_address" not in cols:
                self.conn.execute("ALTER TABLE sessions ADD server_address TEXT")
            if "port" not in cols:
                self.conn.execute("ALTER TABLE sessions ADD port INTEGER")

    async def update(self) -> None:
        version = await self.version()

        if version is None:
            # Corrupt / empty version table — treat as brand new schema.
            log.warning("Session version missing; recreating schema metadata")
            await self.loop.run_in_executor(
                self.executor,
                lambda: self.conn.execute(
                    "INSERT OR REPLACE INTO version VALUES (?)",
                    (self.VERSION,),
                ),
            )
            return

        if version == 1:
            await self.loop.run_in_executor(self.executor, self._update_from_one_impl)
            version += 1

        if version == 2:
            await self.loop.run_in_executor(self.executor, self._update_from_two_impl)
            version += 1

        if version == 3:
            await self.loop.run_in_executor(self.executor, self._update_from_three_impl)
            version += 1

        if version == 4:
            await self.loop.run_in_executor(self.executor, self._update_from_four_impl)
            version += 1

        if version == 5:
            await self.loop.run_in_executor(self.executor, self._update_from_five_impl)
            version += 1

        if version == 6:
            await self.loop.run_in_executor(self.executor, self._update_from_six_impl)
            version += 1

        # Final safety net: if a session was already at VERSION (or jumped
        # through IF NOT EXISTS paths), still normalize usernames for 2.7.x files.
        if version >= self.VERSION:
            await self.loop.run_in_executor(
                self.executor,
                self._migrate_usernames_table_locked,
            )

        await self.version(version)

    def _migrate_usernames_table_locked(self) -> None:
        with self.conn:
            self._migrate_usernames_table()

    def _acquire_process_lock_impl(self, path) -> None:
        """Take a fail-fast cross-process advisory lock for a file session."""
        if fcntl is None:
            log.warning(
                "Cross-process session locking is unavailable on this platform"
            )
            return

        lock_path = str(path) + ".lock"
        lock_file = open(lock_path, "a+b")
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            lock_file.close()
            msg = (
                f"Session file {path} is already in use by another process "
                f"(lock: {lock_path})"
            )
            raise StorageLockConflictError(msg) from e

        self._lock_file = lock_file

    def _close_impl(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

        if self._lock_file is not None:
            try:
                if fcntl is not None:
                    fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
            finally:
                self._lock_file.close()
                self._lock_file = None

    def _connect_impl(self, path) -> None:
        self.conn = sqlite3.connect(str(path), timeout=1, check_same_thread=False)

        with self.conn:
            if self.use_wal:
                self.conn.execute("PRAGMA journal_mode=WAL").close()
            else:
                self.conn.execute("PRAGMA journal_mode=DELETE").close()
            self.conn.execute("PRAGMA synchronous=NORMAL").close()
            self.conn.execute("PRAGMA temp_store=1").close()

    def _create_impl(self) -> None:
        with self.conn:
            self.conn.executescript(SCHEMA)

            self.conn.execute(
                "INSERT INTO version VALUES (?)",
                (self.VERSION,),
            )

            self.conn.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (2, None, None, None, 0, None, None, None, None),
            )

    async def _unpack_if_session_string(self) -> None:
        if not self.session_string:
            return

        string_length = len(self.session_string)
        b64_string_unpack = base64.urlsafe_b64decode(
            self.session_string + "=" * (-string_length % 4)
        )

        # Old format
        if string_length in [self.SESSION_STRING_SIZE, self.SESSION_STRING_SIZE_64]:
            if string_length == self.SESSION_STRING_SIZE:
                string_format = self.OLD_SESSION_STRING_FORMAT
            else:
                string_format = self.OLD_SESSION_STRING_FORMAT_64

            dc_id, test_mode, auth_key, user_id, is_bot = struct.unpack(
                string_format, b64_string_unpack
            )

            await self.dc_id(dc_id)
            await self.test_mode(test_mode)
            await self.auth_key(auth_key)
            await self.user_id(user_id)
            await self.is_bot(is_bot)
            await self.date(0)

            log.warning(
                "You are using an old session string format. Use export_session_string to update",
            )
            return

        # Telethon format
        if self.is_telethon_string:
            string = self.session_string[1:]
            ip_len = 4 if len(string) == 352 else 16
            dc_id, _ip, _port, auth_key = struct.unpack(
                f">B{ip_len}sH256s",
                base64.urlsafe_b64decode(string),
            )
            api_id = 0
            test_mode = False
            user_id = 9999
            is_bot = False
        else:
            # pyroblack / Pyrogram format (standard)
            dc_id, api_id, test_mode, auth_key, user_id, is_bot = struct.unpack(
                self.SESSION_STRING_FORMAT, b64_string_unpack
            )

        await self.dc_id(dc_id)
        await self.api_id(api_id)
        await self.test_mode(test_mode)
        await self.auth_key(auth_key)
        await self.user_id(user_id)
        await self.is_bot(is_bot)
        await self.date(0)

    async def create(self):
        return await self.loop.run_in_executor(self.executor, self._create_impl)

    async def open(self) -> None:
        if self.in_memory:
            conn_func = partial(
                sqlite3.connect, self.database, timeout=1, check_same_thread=False
            )
            self.conn = await self.loop.run_in_executor(self.executor, conn_func)
            await self.create()
            await self._unpack_if_session_string()
            return

        path = self.database
        file_exists = isinstance(path, Path) and path.is_file()

        try:
            await self.loop.run_in_executor(
                self.executor, self._acquire_process_lock_impl, path
            )
            await self.loop.run_in_executor(self.executor, self._connect_impl, path)
        except Exception:
            with contextlib.suppress(Exception):
                await self.loop.run_in_executor(self.executor, self._close_impl)
            self.executor.shutdown()
            self._executor = None
            raise

        if not file_exists:
            await self.create()
        else:
            await self.update()

        await self._unpack_if_session_string()

    async def save(self) -> None:
        await self.date(int(time.time()))
        await self.loop.run_in_executor(self.executor, self.conn.commit)

    async def close(self) -> None:
        if self._cache_flush_task is not None and not self._cache_flush_task.done():
            # The delay is bounded to CACHE_WRITE_BATCH_INTERVAL. Cancelling it
            # could lose a batch that had already been popped for the executor,
            # so close simply rides out the short delay and then flushes any
            # writes that raced it.
            await self._cache_flush_task
        await self.flush_cache_writes()

        if self.conn is not None or self._lock_file is not None:
            await self.loop.run_in_executor(self.executor, self._close_impl)
        self.executor.shutdown()
        self._executor = None

    async def delete(self) -> None:
        if not self.in_memory:
            if self.conn is not None or self._lock_file is not None:
                await self.close()
            Path(self.database).unlink()
            with contextlib.suppress(FileNotFoundError):
                Path(str(self.database) + ".lock").unlink()

    def _update_peers_sql(self, peers) -> None:
        peers_data = []
        usernames_data = []
        ids_to_delete = []
        for id, access_hash, type, usernames, phone_number in peers:
            ids_to_delete.append((id,))
            peers_data.append((id, access_hash, type, phone_number))

            if usernames:
                usernames_data.extend([(id, username) for username in usernames])

        self.conn.executemany(
            "REPLACE INTO peers (id, access_hash, type, phone_number) VALUES (?, ?, ?, ?)",
            peers_data,
        )

        self.conn.executemany(
            "DELETE FROM usernames WHERE id = ?",
            ids_to_delete,
        )

        if usernames_data:
            self.conn.executemany(
                "REPLACE INTO usernames (id, username) VALUES (?, ?)",
                usernames_data,
            )

    def _update_peers_impl(self, peers) -> None:
        with self.conn:
            self._update_peers_sql(peers)

    async def _queue_cache_write(self, kind: str, payload) -> None:
        """Queue a loss-tolerant cache write for one batched transaction.

        Peer/username cache writes are rebuildable, so they may wait briefly to
        coalesce. Auth keys, endpoint state and update state deliberately do not
        use this path: those writes remain immediate because their crash window
        affects correctness rather than cache freshness.
        """
        future = self.loop.create_future()
        self._cache_write_ops.append((kind, payload, future))

        if self._cache_flush_task is None or self._cache_flush_task.done():
            self._cache_flush_task = self.loop.create_task(
                self._flush_cache_writes_later()
            )

        await future

    async def _flush_cache_writes_later(self) -> None:
        await asyncio.sleep(self.CACHE_WRITE_BATCH_INTERVAL)
        await self.flush_cache_writes()

    def _flush_cache_writes_impl(self, ops) -> None:
        with self.conn:
            for kind, payload, _future in ops:
                if kind == "peers":
                    self._update_peers_sql(payload)
                elif kind == "usernames":
                    self._update_usernames_sql(payload)
                else:
                    msg = f"Unknown cache write kind: {kind}"
                    raise ValueError(msg)

    async def flush_cache_writes(self) -> None:
        """Flush queued peer/username writes, preserving their original order."""
        while self._cache_write_ops:
            ops = self._cache_write_ops
            self._cache_write_ops = []
            try:
                await self.loop.run_in_executor(
                    self.executor, self._flush_cache_writes_impl, ops
                )
            except Exception as e:
                for _kind, _payload, future in ops:
                    if not future.done():
                        future.set_exception(e)
                raise

            for _kind, _payload, future in ops:
                if not future.done():
                    future.set_result(None)

    async def update_peers(self, peers: list[tuple[int, int, str, list[str], str]]):
        return await self._queue_cache_write("peers", peers)

    def _update_usernames_sql(self, usernames: list[tuple[int, list[str]]]) -> None:
        self.conn.executemany(
            "DELETE FROM usernames WHERE id = ?", [(id,) for id, _ in usernames]
        )

        self.conn.executemany(
            "REPLACE INTO usernames (id, username) VALUES (?, ?)",
            [
                (id, username)
                for id, usernames in usernames
                for username in usernames
            ],
        )

    def _update_usernames_impl(self, usernames: list[tuple[int, list[str]]]) -> None:
        with self.conn:
            self._update_usernames_sql(usernames)

    async def update_usernames(self, usernames: list[tuple[int, list[str]]]):
        return await self._queue_cache_write("usernames", usernames)

    def _update_state_impl(self, value: tuple[int, int, int, int, int] = _MISSING):
        if value is _MISSING:
            return self.conn.execute(
                "SELECT id, pts, qts, date, seq FROM update_state ORDER BY date ASC",
            ).fetchall()
        with self.conn:
            if isinstance(value, int):
                self.conn.execute(
                    "DELETE FROM update_state WHERE id = ?",
                    (value,),
                )
            else:
                self.conn.execute(
                    "INSERT INTO update_state (id, pts, qts, date, seq) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET "
                    "pts = CASE "
                    "WHEN excluded.pts IS NULL THEN pts "
                    "WHEN pts IS NULL OR excluded.pts > pts THEN excluded.pts "
                    "ELSE pts END, "
                    "qts = CASE "
                    "WHEN excluded.qts IS NULL THEN qts "
                    "WHEN qts IS NULL OR excluded.qts > qts THEN excluded.qts "
                    "ELSE qts END, "
                    "date = COALESCE(excluded.date, date), "
                    "seq = COALESCE(excluded.seq, seq)",
                    value,
                )
        return None

    async def update_state(self, value: tuple[int, int, int, int, int] = _MISSING):
        return await self.loop.run_in_executor(
            self.executor, self._update_state_impl, value
        )

    def _get_peer_by_id_impl(self, peer_id: int):
        with self.conn:
            return self.conn.execute(
                "SELECT id, access_hash, type FROM peers WHERE id = ?",
                (peer_id,),
            ).fetchone()

    async def get_peer_by_id(self, peer_id: int):
        r = await self.loop.run_in_executor(
            self.executor, self._get_peer_by_id_impl, peer_id
        )

        if r is None:
            msg = f"ID not found: {peer_id}"
            raise KeyError(msg)

        return get_input_peer(*r)

    def _get_peer_by_username_impl(self, username: str):
        with self.conn:
            return self.conn.execute(
                "SELECT p.id, p.access_hash, p.type, p.last_update_on FROM peers p "
                "JOIN usernames u ON p.id = u.id "
                "WHERE u.username = ? "
                "ORDER BY p.last_update_on DESC",
                (username,),
            ).fetchone()

    async def get_peer_by_username(self, username: str):
        r = await self.loop.run_in_executor(
            self.executor, self._get_peer_by_username_impl, username
        )

        if r is None:
            msg = f"Username not found: {username}"
            raise KeyError(msg)

        if abs(time.time() - r[3]) > self.USERNAME_TTL:
            msg = f"Username expired: {username}"
            raise KeyError(msg)

        return get_input_peer(*r[:3])

    def _get_peer_by_phone_number_impl(self, phone_number: str):
        with self.conn:
            return self.conn.execute(
                "SELECT id, access_hash, type FROM peers WHERE phone_number = ?",
                (phone_number,),
            ).fetchone()

    async def get_peer_by_phone_number(self, phone_number: str):
        r = await self.loop.run_in_executor(
            self.executor, self._get_peer_by_phone_number_impl, phone_number
        )

        if r is None:
            msg = f"Phone number not found: {phone_number}"
            raise KeyError(msg)

        return get_input_peer(*r)

    def _get_impl(self, attr: str):
        with self.conn:
            return self.conn.execute(f"SELECT {attr} FROM sessions").fetchone()[0]

    async def _get(self, attr: str):
        return await self.loop.run_in_executor(self.executor, self._get_impl, attr)

    def _set_impl(self, attr: str, value: Any):
        with self.conn:
            return self.conn.execute(f"UPDATE sessions SET {attr} = ?", (value,))

    async def _set(self, attr: str, value: Any):
        return await self.loop.run_in_executor(
            self.executor, self._set_impl, attr, value
        )

    async def _accessor(self, attr: str, value: Any = _MISSING):
        return (
            await self._get(attr)
            if value is _MISSING
            else await self._set(attr, value)
        )

    def _get_version_impl(self):
        with self.conn:
            return self.conn.execute("SELECT number FROM version").fetchone()[0]

    def _set_version_impl(self, value):
        with self.conn:
            return self.conn.execute("UPDATE version SET number = ?", (value,))

    async def dc_id(self, value: int = _MISSING):
        return await self._accessor("dc_id", value)

    async def api_id(self, value: int = _MISSING):
        return await self._accessor("api_id", value)

    async def test_mode(self, value: bool = _MISSING):
        return await self._accessor("test_mode", value)

    async def auth_key(self, value: bytes = _MISSING):
        return await self._accessor("auth_key", value)

    async def date(self, value: int = _MISSING):
        return await self._accessor("date", value)

    async def user_id(self, value: int = _MISSING):
        return await self._accessor("user_id", value)

    async def is_bot(self, value: bool = _MISSING):
        return await self._accessor("is_bot", value)

    async def server_address(self, value: str = _MISSING):
        return await self._accessor("server_address", value)

    async def port(self, value: int = _MISSING):
        return await self._accessor("port", value)

    async def version(self, value: int = _MISSING):
        if value is _MISSING:
            return await self.loop.run_in_executor(
                self.executor, self._get_version_impl
            )
        return await self.loop.run_in_executor(
            self.executor, self._set_version_impl, value
        )
