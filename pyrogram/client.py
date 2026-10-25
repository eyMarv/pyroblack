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
import logging
import math
import os
import platform
import re
import shutil
import sys
import time
from concurrent.futures.thread import ThreadPoolExecutor
from datetime import datetime, timedelta
from hashlib import sha256
from importlib import import_module
from io import BytesIO, StringIO
from mimetypes import MimeTypes
from pathlib import Path
from typing import TYPE_CHECKING, Callable

import pyrogram
from pyrogram import __version__, enums, raw, utils
from pyrogram.crypto import aes
from pyrogram.errors import (
    AuthBytesInvalid,
    BadRequest,
    CDNFileHashMismatch,
    ChannelInvalid,
    ChannelPrivate,
    FloodPremiumWait,
    FloodWait,
    PersistentTimestampInvalid,
    PersistentTimestampOutdated,
    SessionPasswordNeeded,
    VolumeLocNotFound,
)
from pyrogram.handlers.handler import Handler
from pyrogram.methods import Methods
from pyrogram.session import Auth, Session
from pyrogram.storage import SQLiteStorage, Storage
from pyrogram.types import SentCode, TermsOfService, User
from pyrogram.utils import MIN_MONOFORUM_CHANNEL_ID, ainput

from .connection import Connection
from .connection.transport import TCP, TCPAbridged
from .dispatcher import Dispatcher
from .file_id import FileId, FileType, ThumbnailSource
from .mime_types import mime_types
from .parser import Parser
from .session.internals import MsgId
from .streaming import (
    ReadAhead,
    RequestGate,
    get_download_budget,
    transfer_budget,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

log = logging.getLogger(__name__)


class Client(Methods):
    """Pyrogram Client, the main means for interacting with Telegram.

    Parameters
    ----------
        name (``str``):
            A name for the client, e.g.: "my_account".

        api_id (``int`` | ``str``, *optional*):
            The *api_id* part of the Telegram API key, as integer or string.
            E.g.: 12345 or "12345".

        api_hash (``str``, *optional*):
            The *api_hash* part of the Telegram API key, as string.
            E.g.: "0123456789abcdef0123456789abcdef".

        app_version (``str``, *optional*):
            Application version.
            Defaults to "Pyrogram x.y.z".

        device_model (``str``, *optional*):
            Device model.
            Defaults to *platform.python_implementation() + " " + platform.python_version()*.

        system_version (``str``, *optional*):
            Operating System version.
            Defaults to *platform.system() + " " + platform.release()*.

        lang_pack (``str``, *optional*):
            Name of the language pack used on the client.
            Defaults to "" (empty string).

        lang_code (``str``, *optional*):
            Code of the language used on the client, in ISO 639-1 standard.
            Defaults to "en".

        system_lang_code (``str``, *optional*):
            Code of the language used on the system, in ISO 639-1 standard.
            Defaults to "en".

        ipv6 (``bool``, *optional*):
            Pass True to connect to Telegram using IPv6.
            Defaults to False (IPv4).

        proxy (``dict``, *optional*):
            The Proxy settings as dict.
            E.g.: *dict(scheme="socks5", hostname="11.22.33.44", port=1234, username="user", password="pass")*.
            The *username* and *password* can be omitted if the proxy doesn't require authorization.

        test_mode (``bool``, *optional*):
            Enable or disable login to the test servers.
            Only applicable for new sessions and will be ignored in case previously created sessions are loaded.
            Defaults to False.

        bot_token (``str``, *optional*):
            Pass the Bot API token to create a bot session, e.g.: "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11"
            Only applicable for new sessions.

        session_string (``str``, *optional*):
            Pass a session string to load the session from a session string.
            Do you want a .session file? Use ``in_memory=False``,
            for in-memory use ``in_memory=True``.

        is_telethon_string (``bool``, *optional*):
            ``True`` if your provided session_string is in the telethon format.
            Requires ``session_string`` to be filled.

        use_qrcode (``bool``, *optional*):
            Pass True to sign in using a QR code.
            Defaults to False.

        in_memory (``bool``, *optional*):
            Pass True to start an in-memory session that will be discarded as soon as the client stops.
            In order to reconnect again using an in-memory session without having to login again, you can use
            :meth:`~pyrogram.Client.export_session_string` before stopping the client to get a session string you can
            pass to the ``session_string`` parameter.
            Defaults to False.

        alt_port (``bool``, *optional*):
            Pass True to connect to Telegram using alternative port (5222).
            Defaults to False (443).

        phone_number (``str``, *optional*):
            Pass the phone number as string (with the Country Code prefix included) to avoid entering it manually.
            Only applicable for new sessions.

        phone_code (``str``, *optional*):
            Pass the phone code as string (for test numbers only) to avoid entering it manually.
            Only applicable for new sessions.

        password (``str``, *optional*):
            Pass the Two-Step Verification password as string (if required) to avoid entering it manually.
            Only applicable for new sessions.

        workers (``int``, *optional*):
            Number of maximum concurrent workers for handling incoming updates.
            Defaults to ``min(32, os.cpu_count() + 4)``.

        workdir (``str``, *optional*):
            Define a custom working directory.
            The working directory is the location in the filesystem where Pyrogram will store the session files.
            Defaults to the parent directory of the main script.

        plugins (``dict``, *optional*):
            Smart Plugins settings as dict, e.g.: *dict(root="plugins")*.

        parse_mode (:obj:`~pyrogram.enums.ParseMode`, *optional*):
            Set the global parse mode of the client. By default, texts are parsed using both Markdown and HTML styles.
            You can combine both syntaxes together.

        no_updates (``bool``, *optional*):
            Pass True to disable incoming updates.
            When updates are disabled the client can't receive messages or other updates.
            Useful for batch programs that don't need to deal with updates.
            Defaults to False (updates enabled and received).

        skip_updates (``bool``, *optional*):
            Pass True to skip pending updates that arrived while the client was offline.
            Defaults to True.

        takeout (``bool``, *optional*):
            Pass True to let the client use a takeout session instead of a normal one, implies *no_updates=True*.
            Useful for exporting Telegram data. Methods invoked inside a takeout session (such as get_chat_history,
            download_media, ...) are less prone to throw FloodWait exceptions.
            Only available for users, bots will ignore this parameter.
            Defaults to False (normal session).

        sleep_threshold (``int``, *optional*):
            Set a sleep threshold for flood wait exceptions happening globally in this client instance, below which any
            request that raises a flood wait will be automatically invoked again after sleeping for the required amount
            of time. Flood wait exceptions requiring higher waiting times will be raised.
            Defaults to 10 seconds.

        hide_password (``bool``, *optional*):
            Pass True to hide the password when typing it during the login.
            Defaults to False, because ``getpass`` (the library used) is known to be problematic in some
            terminal environments.

        max_concurrent_transmissions (``int``, *optional*):
            Set the maximum amount of concurrent transmissions (uploads & downloads).
            A value that is too high may result in network related issues.
            Defaults to 1.

        max_message_cache_size (``int``, *optional*):
            Set the maximum size of the message cache.
            Defaults to 10000.

        max_business_user_connection_cache_size (``int``, *optional*):
            Set the maximum size of the message cache.
            Defaults to 10000.

        storage_engine (:obj:`~pyrogram.storage.Storage`, *optional*):
            Pass an instance of your own implementation of session storage engine.
            Useful when you want to store your session in databases like Mongo, Redis, etc.
            :doc:`Storage Engines <../../topics/storage-engines>`

        no_joined_notifications (``bool``, *optional*):
            Pass True to disable notification about the current user joining Telegram for other users that added them to contact list.
            Pass False to Notify people on Telegram who know my phone number that I signed up.
            Defaults to False

        client_platform (:obj:`~pyrogram.enums.ClientPlatform`, *optional*):
            The platform where this client is running.
            Defaults to 'other'

        link_preview_options (:obj:`~pyrogram.types.LinkPreviewOptions`, *optional*):
            Set the global link preview options for the client. By default, no link preview option is set.

        fetch_replies (``int``, *optional*):
            Set the number of replies to be fetched when parsing the :obj:`~pyrogram.types.Message` object. Defaults to 1.
            :doc:`More on Errors <../../api/errors/index>`

    """

    APP_VERSION = f"pyroblack {__version__}"
    DEVICE_MODEL = f"{platform.python_implementation()} {platform.python_version()}"
    SYSTEM_VERSION = f"{platform.system()} {platform.release()}"

    LANG_PACK = ""
    LANG_CODE = "en"
    SYSTEM_LANG_CODE = "en-US"

    PARENT_DIR = Path(sys.argv[0]).parent

    INVITE_LINK_RE = re.compile(
        r"^(?:https?://)?(?:www\.)?(?:t(?:elegram)?\.(?:org|me|dog)/(?:joinchat/|\+))([\w-]+)$"
    )
    TME_PUBLIC_LINK_RE = re.compile(
        r"^(?:https?://)?(?:www|([\w-]+)\.)?(?:t(?:elegram)?\.(?:org|me|dog))/?([\w-]+)?$"
    )
    INVOICE_LINK_RE = re.compile(
        r"^(?:https?://)?(?:www\.)?(?:t(?:elegram)?\.(?:org|me|dog)/\$)([\w-]+)$"
    )
    WORKERS = min(32, (os.cpu_count() or 0) + 4)  # os.cpu_count() can be None
    WORKDIR = PARENT_DIR

    # Interval of seconds in which the updates watchdog will kick in
    UPDATES_WATCHDOG_INTERVAL = 10 * 60

    # Raised from 1 (PyroTGFork default) to 16 to match wzgram's throughput
    # model. One concurrent transmission left the media session pool idle
    # under multi-file bots. Callers can still lower it via the constructor.
    MAX_CONCURRENT_TRANSMISSIONS = 16
    # Parallel GetFile workers per download (each holds ~1 chunk in
    # flight). Per-stream ceiling ≈ POOL_SIZE x chunk_size / RTT:
    # 8 x 1 MiB @50ms ≈ 160 MiB/s, @80ms ≈ 100 MiB/s. Bounded globally
    # by the process download budget (streaming.py).
    DOWNLOAD_POOL_SIZE = 8
    MAX_CACHE_SIZE = 10000

    # Media-session pool ceiling shared by concurrent uploads on one DC
    # (wzgram parity). Each pool session drives a dedicated TCP connection —
    # connection count is what lifts upload throughput past per-link shaping.
    MEDIA_POOL_CAP = 16

    # Idle pooled media sessions are reaped after this many seconds without
    # use (uploads recreate them on demand). Keeps a quiet client from holding
    # a dozen sockets open forever.
    MEDIA_SESSION_IDLE_TIMEOUT = int(
        os.environ.get("PYROBLACK_MEDIA_SESSION_IDLE_TIMEOUT", 300)
    )
    MEDIA_SESSION_REAP_INTERVAL = 60

    # Client-wide cap on queued-but-unsent upload parts (512 KiB each →
    # 64 slots ≈ 32 MiB max in flight across all concurrent uploads).
    MAX_READ_AHEAD_CHUNKS = int(os.environ.get("PYROBLACK_MAX_READ_AHEAD", 64))

    # pyroblack <= 2.7.6 named these MAX_MESSAGE_CACHE_SIZE / MAX_DOWNLOAD_WORKERS
    # and applications read them to size their own pools. Kept as aliases of the
    # current names so those reads still resolve.
    MAX_MESSAGE_CACHE_SIZE = MAX_CACHE_SIZE
    MAX_DOWNLOAD_WORKERS = DOWNLOAD_POOL_SIZE

    mimetypes = MimeTypes()
    mimetypes.readfp(StringIO(mime_types))

    def __init__(
        self,
        name: str,
        api_id: int | str | None = None,
        api_hash: str | None = None,
        app_version: str = APP_VERSION,
        device_model: str = DEVICE_MODEL,
        system_version: str = SYSTEM_VERSION,
        lang_pack: str = LANG_PACK,
        lang_code: str = LANG_CODE,
        system_lang_code: str = SYSTEM_LANG_CODE,
        ipv6: bool = False,
        alt_port: bool = False,
        proxy: dict | None = None,
        test_mode: bool = False,
        bot_token: str | None = None,
        session_string: str | None = None,
        is_telethon_string: bool = False,
        use_qrcode: bool | None = False,
        in_memory: bool | None = None,
        phone_number: str | None = None,
        phone_code: str | None = None,
        password: str | None = None,
        workers: int = WORKERS,
        workdir: str = WORKDIR,
        plugins: dict | None = None,
        parse_mode: enums.ParseMode = enums.ParseMode.DEFAULT,
        no_updates: bool | None = None,
        skip_updates: bool = True,
        takeout: bool | None = None,
        sleep_threshold: int = Session.SLEEP_THRESHOLD,
        hide_password: bool = False,
        max_concurrent_transmissions: int = MAX_CONCURRENT_TRANSMISSIONS,
        max_message_cache_size: int = MAX_CACHE_SIZE,
        max_business_user_connection_cache_size: int = MAX_CACHE_SIZE,
        # pyroblack <= 2.7.6 accepted max_download_workers; download parallelism is
        # now driven by the concurrent-transmission pool, so the value is accepted
        # for call-site compatibility and stored unused (no internal code reads it).
        max_download_workers: int | None = None,
        storage_engine: Storage = None,
        storage: Storage = None,  # alias for storage_engine (pyroblack <= 2.7.2)
        upload_boost: bool = False,  # accepted for <=2.7.2; concurrent txns handle this now
        no_joined_notifications: bool = False,
        init_params: raw.types.JsonObject = None,
        client_platform: enums.ClientPlatform = enums.ClientPlatform.OTHER,
        link_preview_options: types.LinkPreviewOptions = None,
        fetch_replies: int = 1,
        connection_factory: type[Connection] = Connection,
        protocol_factory: type[TCP] = TCPAbridged,
        connection_mode: int = 1,
        download_budget_bytes: int | None = None,
        _un_docu_gnihts: list | None = None,
    ) -> None:
        if _un_docu_gnihts is None:
            _un_docu_gnihts = []
        super().__init__()

        self.name = name
        self.api_id = int(api_id) if api_id else None
        self.api_hash = api_hash
        self.app_version = app_version
        self.device_model = device_model
        self.system_version = system_version
        self.lang_pack = lang_pack.lower()
        self.lang_code = lang_code.lower()
        self.system_lang_code = system_lang_code
        self.ipv6 = ipv6
        self.alt_port = alt_port
        self.proxy = proxy
        self.test_mode = test_mode
        self.bot_token = bot_token
        self.session_string = session_string
        self.is_telethon_string = is_telethon_string
        self.use_qrcode = use_qrcode
        self.in_memory = in_memory
        self.phone_number = phone_number
        self.phone_code = phone_code
        self.password = password
        self.workers = workers
        self.workdir = Path(workdir)
        self.plugins = plugins
        self.parse_mode = parse_mode
        self.no_updates = no_updates
        self.skip_updates = skip_updates
        self.takeout = takeout
        self.sleep_threshold = sleep_threshold
        self.hide_password = hide_password
        self.max_concurrent_transmissions = max_concurrent_transmissions
        self.max_message_cache_size = max_message_cache_size
        self.max_business_user_connection_cache_size = (
            max_business_user_connection_cache_size
        )
        self.no_joined_notifications = no_joined_notifications
        self.init_params = init_params
        self.client_platform = client_platform
        self.connection_factory = connection_factory
        self.protocol_factory = protocol_factory
        # Transport mode passed to Connection: 1 = TCPAbridged (non-obfuscated,
        # no per-frame CTR-AES — matches wzgram's proven-fast default and is
        # the right choice for a bot on a VPS). 3 = TCPAbridgedO (obfuscated),
        # only needed to defeat ISP/DPI fingerprinting on censored networks.
        self.connection_mode = connection_mode
        self._un_docu_gnihts = _un_docu_gnihts
        self.link_preview_options = link_preview_options
        self.fetch_replies = fetch_replies
        # Kept for attribute access by older bots; networking already parallelizes uploads.
        self.upload_boost = upload_boost
        # pyroblack <= 2.7.6 stored max_download_workers; download parallelism is now
        # pool-driven. Stored for attribute compatibility, not read internally.
        self.max_download_workers = max_download_workers

        # Process-wide cap on in-flight download bytes (shared by every client
        # in the process). Downloads queue for budget instead of growing RSS.
        if download_budget_bytes is not None:
            get_download_budget().set_total(download_budget_bytes)

        self.executor = ThreadPoolExecutor(self.workers, thread_name_prefix="Handler")

        if self.in_memory is None:
            self.in_memory = bool(self.session_string)

        # storage= is the pre-2.8 name for storage_engine=
        storage_engine = storage_engine or storage

        if isinstance(storage_engine, Storage):
            self.storage = storage_engine
        else:
            self.storage = SQLiteStorage(
                self.name,
                workdir=self.workdir,
                session_string=self.session_string,
                is_telethon_string=self.is_telethon_string,
                in_memory=self.in_memory,
            )

        self.media_sessions: dict[int, Session] = {}
        self.media_sessions_lock = asyncio.Lock()

        # Persistent media-session pools (ported from wzgram). Upload sessions
        # are created once per DC and reused across every upload instead of
        # being rebuilt (TCP + auth handshake) for each file. This is the single
        # biggest upload-throughput and stability win: no per-file reconnect
        # storms, no repeated InitConnection timeouts.
        self.media_session_pools: dict[int, list] = {}
        self._media_sessions_locks: dict[int, asyncio.Lock] = {}
        # Aggregate pool demand across concurrent uploads (wzgram model): two
        # overlapping uploads each asking for N sessions grow the shared pool
        # to min(demand, MEDIA_POOL_CAP) once, instead of racing to build N
        # apiece.
        self._media_pool_demand: dict[int, int] = {}
        # Bounds how many session handshakes run at once — a pool refill is a
        # burst of TCP connects and swamping them self-induced timeouts.
        self._session_creation_gate = asyncio.Semaphore(4)

        self.dispatcher = Dispatcher(self)
        self.rnd_id = MsgId
        self.parser = Parser(self)
        self.session = None

        self.save_file_semaphore = asyncio.Semaphore(self.max_concurrent_transmissions)
        self.get_file_semaphore = asyncio.Semaphore(self.max_concurrent_transmissions)

        self.is_connected = None
        self.is_initialized = None

        self.takeout_id = None

        self.invoke_err_handler = None

        self.start_handler = None
        self.stop_handler = None
        self.connect_handler = None
        self.disconnect_handler = None

        from pyrogram.enums import ListenerTypes

        self.listeners = {
            ListenerTypes.MESSAGE: [],
            ListenerTypes.CALLBACK_QUERY: [],
        }

        # TODO: fix conditions here
        self.me: User | None = None

        self.message_cache = Cache(self.max_message_cache_size)
        self.business_user_connection_cache = Cache(
            self.max_business_user_connection_cache_size
        )

        # Sometimes, for some reason, the server will stop sending updates and will only respond to pings.
        # This watchdog will invoke updates.GetState in order to wake up the server and enable it sending updates again
        # after some idle time has been detected.
        self.updates_watchdog_task = None
        self.updates_watchdog_event = asyncio.Event()
        self.last_update_time = datetime.now()

        # Idle-media-session reaper (wzgram parity).
        self.media_pool_reaper_task = None
        self.media_pool_reaper_event = asyncio.Event()

        self.loop = utils.get_event_loop()

    def __enter__(self):
        return self.start()

    def __exit__(self, *args):
        with contextlib.suppress(ConnectionError):
            self.stop()

    async def __aenter__(self):
        return await self.start()

    async def __aexit__(self, *args):
        with contextlib.suppress(ConnectionError):
            await self.stop()

    async def updates_watchdog(self) -> None:
        while True:
            try:
                await asyncio.wait_for(
                    self.updates_watchdog_event.wait(), self.UPDATES_WATCHDOG_INTERVAL
                )
            except asyncio.TimeoutError:
                pass
            else:
                break

            if datetime.now() - self.last_update_time > timedelta(
                seconds=self.UPDATES_WATCHDOG_INTERVAL
            ):
                await self.invoke(raw.functions.updates.GetState())

    @property
    def read_ahead_slots(self) -> asyncio.Semaphore:
        # Shared per-loop budget bounding queued-but-unsent upload parts across
        # every client on the loop (wzgram parity).
        return transfer_budget(self.MAX_READ_AHEAD_CHUNKS)

    async def media_pool_reaper(self) -> None:
        """Close media sessions that have gone idle since their transfer ended."""
        while True:
            try:
                await asyncio.wait_for(
                    self.media_pool_reaper_event.wait(),
                    self.MEDIA_SESSION_REAP_INTERVAL,
                )
            except asyncio.TimeoutError:
                pass
            else:
                break

            try:
                await self.reap_media_sessions()
            except Exception:
                log.exception("Media session reaper failed")

    async def reap_media_sessions(self, idle_timeout: int | None = None) -> int:
        """Stop pooled and per-DC media sessions unused longer than *idle_timeout*.

        The main session is never stopped. Sessions with requests still in
        flight, or currently restarting, are kept regardless of age.
        """
        if idle_timeout is None:
            idle_timeout = self.MEDIA_SESSION_IDLE_TIMEOUT

        now = time.monotonic()
        reaped = 0

        for dc_id in list(self.media_session_pools):
            lock = self._media_sessions_locks.setdefault(dc_id, asyncio.Lock())

            async with lock:
                pool = self.media_session_pools.get(dc_id) or []
                keep = []

                for session in pool:
                    if (
                        session.results
                        or session.is_restarting
                        or now - session.last_used < idle_timeout
                    ):
                        keep.append(session)
                        continue

                    try:
                        await session.stop()
                    except Exception:
                        log.exception("Error stopping idle media session")

                    reaped += 1

                if keep:
                    self.media_session_pools[dc_id] = keep
                else:
                    self.media_session_pools.pop(dc_id, None)

        for dc_id, session in list(self.media_sessions.items()):
            if (
                session.results
                or session.is_restarting
                or now - session.last_used < idle_timeout
            ):
                continue

            self.media_sessions.pop(dc_id, None)

            try:
                await session.stop()
            except Exception:
                log.exception("Error stopping idle media session")

            reaped += 1

        if reaped:
            log.info("Reaped %d idle media session(s)", reaped)

        return reaped

    async def authorize(self) -> User:
        if self.bot_token:
            return await self.sign_in_bot(self.bot_token)

        while True:
            try:
                if not self.phone_number:
                    while True:
                        value = await ainput("Enter phone number or bot token: ")

                        if not value:
                            continue

                        confirm = (
                            await ainput(f'Is "{value}" correct? (y/N): ')
                        ).lower()

                        if confirm == "y":
                            break

                    if ":" in value:
                        self.bot_token = value
                        return await self.sign_in_bot(value)
                    self.phone_number = value

                sent_code = await self.send_code(self.phone_number)
            except BadRequest:
                self.phone_number = None
                self.bot_token = None
            else:
                break

        if sent_code.type == enums.SentCodeType.SETUP_EMAIL_REQUIRED:
            while True:
                try:
                    while True:
                        email = await ainput("Enter setup email: ", loop=self.loop)

                        if not email:
                            continue

                        confirm = await ainput(
                            f'Is "{email}" correct? (y/N): ', loop=self.loop
                        )

                        if confirm.lower() == "y":
                            break

                    await self.invoke(
                        raw.functions.account.SendVerifyEmailCode(
                            purpose=raw.types.EmailVerifyPurposeLoginSetup(
                                phone_number=self.phone_number,
                                phone_code_hash=sent_code.phone_code_hash,
                            ),
                            email=email,
                        ),
                    )

                    email_code = await ainput(
                        "Enter confirmation code received in setup email: ",
                        loop=self.loop,
                    )

                    email_sent_code = await self.invoke(
                        raw.functions.account.VerifyEmail(
                            purpose=raw.types.EmailVerifyPurposeLoginSetup(
                                phone_number=self.phone_number,
                                phone_code_hash=sent_code.phone_code_hash,
                            ),
                            verification=raw.types.EmailVerificationCode(
                                code=email_code
                            ),
                        ),
                    )

                    if isinstance(
                        email_sent_code, raw.types.account.EmailVerifiedLogin
                    ):
                        sent_code = SentCode._parse(email_sent_code.sent_code)
                except BadRequest:
                    self.phone_number = None
                    self.bot_token = None
                else:
                    break
        else:
            pass

        while True:
            if not self.phone_code:
                self.phone_code = await ainput("Enter confirmation code: ")
            try:
                signed_in = await self.sign_in(
                    self.phone_number, sent_code.phone_code_hash, self.phone_code
                )
            except BadRequest:
                self.phone_code = None
            except SessionPasswordNeeded:
                while True:
                    if not self.password:
                        self.password = await ainput(
                            "Enter password (empty to recover): ",
                            hide=self.hide_password,
                        )

                    try:
                        if not self.password:
                            confirm = await ainput("Confirm password recovery (y/n): ")

                            if confirm == "y":
                                await self.send_recovery_code()

                                while True:
                                    recovery_code = await ainput(
                                        "Enter recovery code: "
                                    )

                                    try:
                                        return await self.recover_password(
                                            recovery_code
                                        )
                                    except BadRequest:
                                        pass
                                    except Exception as e:
                                        log.exception(e)
                                        raise
                            else:
                                self.password = None
                        else:
                            return await self.check_password(self.password)
                    except BadRequest:
                        self.password = None
            else:
                break

        if isinstance(signed_in, User):
            return signed_in

        while True:
            first_name = await ainput("Enter first name: ")
            last_name = await ainput("Enter last name (empty to skip): ")

            try:
                signed_up = await self.sign_up(
                    self.phone_number,
                    sent_code.phone_code_hash,
                    first_name,
                    last_name,
                )
            except BadRequest:
                pass
            else:
                break

        if isinstance(signed_in, TermsOfService):
            await self.accept_terms_of_service(signed_in.id)

        return signed_up

    def set_parse_mode(self, parse_mode: enums.ParseMode | None) -> None:
        """Set the parse mode to be used globally by the client.

        When setting the parse mode with this method, all other methods having a *parse_mode* parameter will follow the
        global value by default.

        Parameters
        ----------
            parse_mode (:obj:`~pyrogram.enums.ParseMode`):
                By default, texts are parsed using both Markdown and HTML styles.
                You can combine both syntaxes together.

        Example:
            .. code-block:: python

                from pyrogram import enums

                # Default combined mode: Markdown + HTML
                await app.send_message(chat_id="me", text="1. **markdown** and <i>html</i>")

                # Force Markdown-only, HTML is disabled
                app.set_parse_mode(enums.ParseMode.MARKDOWN)
                await app.send_message(chat_id="me", text="2. **markdown** and <i>html</i>")

                # Force HTML-only, Markdown is disabled
                app.set_parse_mode(enums.ParseMode.HTML)
                await app.send_message(chat_id="me", text="3. **markdown** and <i>html</i>")

                # Disable the parser completely
                app.set_parse_mode(enums.ParseMode.DISABLED)
                await app.send_message(chat_id="me", text="4. **markdown** and <i>html</i>")

                # Bring back the default combined mode
                app.set_parse_mode(enums.ParseMode.DEFAULT)
                await app.send_message(chat_id="me", text="5. **markdown** and <i>html</i>")

        """
        self.parse_mode = parse_mode

    async def fetch_peers(
        self, peers: list[raw.types.User | raw.types.Chat | raw.types.Channel]
    ) -> bool:
        is_min = False
        parsed_peers = []

        for peer in peers:
            if getattr(peer, "min", False):
                is_min = True
                continue

            usernames = None
            phone_number = None

            if isinstance(peer, raw.types.User):
                peer_id = peer.id
                access_hash = peer.access_hash
                usernames = (
                    [peer.username.lower()]
                    if peer.username
                    else [username.username.lower() for username in peer.usernames]
                    if peer.usernames
                    else None
                )
                phone_number = peer.phone
                peer_type = "bot" if peer.bot else "user"
            elif isinstance(peer, (raw.types.Chat, raw.types.ChatForbidden)):
                peer_id = -peer.id
                access_hash = 0
                peer_type = "group"
            elif isinstance(peer, raw.types.Channel):
                peer_id = utils.get_channel_id(peer.id)
                access_hash = peer.access_hash
                usernames = (
                    [peer.username.lower()]
                    if peer.username
                    else [username.username.lower() for username in peer.usernames]
                    if peer.usernames
                    else None
                )
                peer_type = "channel" if peer.broadcast else "supergroup"
            elif isinstance(peer, raw.types.ChannelForbidden):
                peer_id = utils.get_channel_id(peer.id)
                access_hash = peer.access_hash
                peer_type = "channel" if peer.broadcast else "supergroup"
            else:
                continue

            parsed_peers.append(
                (peer_id, access_hash, peer_type, usernames, phone_number)
            )

        await self.storage.update_peers(parsed_peers)

        return is_min

    async def handle_updates(self, updates) -> None:
        self.last_update_time = datetime.now()

        if isinstance(updates, (raw.types.Updates, raw.types.UpdatesCombined)):
            is_min = any(
                (
                    await self.fetch_peers(updates.users),
                    await self.fetch_peers(updates.chats),
                )
            )

            users = {u.id: u for u in updates.users}
            chats = {c.id: c for c in updates.chats}

            for update in updates.updates:
                channel_id = getattr(
                    getattr(
                        getattr(
                            update,
                            "message",
                            None,
                        ),
                        "peer_id",
                        None,
                    ),
                    "channel_id",
                    None,
                ) or getattr(update, "channel_id", None)

                pts = getattr(update, "pts", None)
                pts_count = getattr(update, "pts_count", None)

                if pts and not self.skip_updates:
                    await self.storage.update_state(
                        (
                            utils.get_channel_id(channel_id) if channel_id else 0,
                            pts,
                            None,
                            updates.date,
                            updates.seq,
                        ),
                    )

                if isinstance(update, raw.types.UpdateChannelTooLong):
                    log.info(update)

                if isinstance(update, raw.types.UpdateNewChannelMessage) and is_min:
                    message = update.message

                    if not isinstance(message, raw.types.MessageEmpty):
                        try:
                            diff = await self.invoke(
                                raw.functions.updates.GetChannelDifference(
                                    channel=await self.resolve_peer(
                                        utils.get_channel_id(channel_id)
                                    ),
                                    filter=raw.types.ChannelMessagesFilter(
                                        ranges=[
                                            raw.types.MessageRange(
                                                min_id=update.message.id,
                                                max_id=update.message.id,
                                            )
                                        ],
                                    ),
                                    pts=pts - pts_count,
                                    limit=pts,
                                    force=False,
                                ),
                            )
                        except (
                            ChannelPrivate,
                            PersistentTimestampOutdated,
                            PersistentTimestampInvalid,
                        ):
                            pass
                        else:
                            if not isinstance(
                                diff, raw.types.updates.ChannelDifferenceEmpty
                            ):
                                users.update({u.id: u for u in diff.users})
                                chats.update({c.id: c for c in diff.chats})

                self.dispatcher.updates_queue.put_nowait((update, users, chats))
        elif isinstance(
            updates, (raw.types.UpdateShortMessage, raw.types.UpdateShortChatMessage)
        ):
            if not self.skip_updates:
                await self.storage.update_state(
                    (
                        0,
                        updates.pts,
                        None,
                        updates.date,
                        None,
                    ),
                )

            diff = await self.invoke(
                raw.functions.updates.GetDifference(
                    pts=updates.pts - updates.pts_count,
                    date=updates.date,
                    qts=-1,
                ),
            )

            if diff.new_messages:
                self.dispatcher.updates_queue.put_nowait(
                    (
                        raw.types.UpdateNewMessage(
                            message=diff.new_messages[0],
                            pts=updates.pts,
                            pts_count=updates.pts_count,
                        ),
                        {u.id: u for u in diff.users},
                        {c.id: c for c in diff.chats},
                    )
                )
            elif diff.other_updates:  # The other_updates list can be empty
                self.dispatcher.updates_queue.put_nowait(
                    (diff.other_updates[0], {}, {})
                )
        elif isinstance(updates, raw.types.UpdateShort):
            self.dispatcher.updates_queue.put_nowait((updates.update, {}, {}))
        elif isinstance(updates, raw.types.UpdatesTooLong):
            log.info(updates)

    async def recover_gaps(self) -> tuple[int, int]:
        if self.skip_updates:
            log.info("Recover gaps disabled in client params. Skipping recovery")
            return (0, 0)

        states = await self.storage.update_state()

        if not states:
            log.info("No states found, skipping recovery")
            return (0, 0)

        message_updates_counter = 0
        other_updates_counter = 0

        log.info("Started gaps recovering...")

        for local_state in states:
            id, local_pts, _local_qts, local_date, local_seq = local_state

            prev_pts = 0

            while True:
                try:
                    diff = await self.invoke(
                        raw.functions.updates.GetChannelDifference(
                            channel=await self.resolve_peer(id),
                            filter=raw.types.ChannelMessagesFilterEmpty(),
                            pts=local_pts,
                            limit=10000,
                            force=False,
                        )
                        if id < 0 or id > MIN_MONOFORUM_CHANNEL_ID
                        else raw.functions.updates.GetDifference(
                            pts=local_pts,
                            date=local_date,
                            qts=0,
                        ),
                    )
                except (
                    ChannelPrivate,
                    ChannelInvalid,
                    PersistentTimestampOutdated,
                    PersistentTimestampInvalid,
                ):
                    break

                if isinstance(diff, raw.types.updates.DifferenceEmpty):
                    await self.storage.update_state(
                        (
                            id,
                            local_pts,
                            None,
                            diff.date,
                            diff.seq,
                        ),
                    )
                    break
                if isinstance(diff, raw.types.updates.DifferenceTooLong):
                    await self.storage.update_state(
                        (
                            id,
                            diff.pts,
                            None,
                            local_date,
                            local_seq,
                        ),
                    )
                    continue
                if isinstance(diff, raw.types.updates.Difference):
                    local_pts = diff.state.pts
                    local_date = diff.state.date
                    local_seq = diff.state.seq
                elif isinstance(diff, raw.types.updates.DifferenceSlice):
                    local_pts = diff.intermediate_state.pts
                    local_date = diff.intermediate_state.date
                    local_seq = diff.intermediate_state.seq

                    if prev_pts == local_pts:
                        break

                    prev_pts = local_pts
                elif isinstance(diff, raw.types.updates.ChannelDifferenceEmpty):
                    await self.storage.update_state(
                        (
                            id,
                            diff.pts,
                            None,
                            local_date,
                            local_seq,
                        ),
                    )
                    break
                elif isinstance(diff, raw.types.updates.ChannelDifferenceTooLong):
                    await self.storage.update_state(
                        (
                            id,
                            diff.dialog.pts,
                            None,
                            local_date,
                            local_seq,
                        ),
                    )
                    continue
                elif isinstance(diff, raw.types.updates.ChannelDifference):
                    local_pts = diff.pts

                users = {i.id: i for i in diff.users}
                chats = {i.id: i for i in diff.chats}

                for message in diff.new_messages:
                    message_updates_counter += 1
                    self.dispatcher.updates_queue.put_nowait(
                        (
                            raw.types.UpdateNewMessage(
                                message=message,
                                pts=local_pts,
                                pts_count=-1,
                            ),
                            users,
                            chats,
                        ),
                    )

                for update in diff.other_updates:
                    other_updates_counter += 1
                    self.dispatcher.updates_queue.put_nowait(
                        (update, users, chats),
                    )

                if isinstance(
                    diff,
                    (raw.types.updates.Difference, raw.types.updates.ChannelDifference),
                ):
                    break

            await self.storage.update_state(
                (
                    id,
                    local_pts,
                    None,
                    local_date,
                    local_seq,
                ),
            )

        log.info(
            "Recovered %s messages and %s updates",
            message_updates_counter,
            other_updates_counter,
        )
        return (message_updates_counter, other_updates_counter)

    async def load_session(self) -> None:
        await self.storage.open()

        session_empty = any(
            [
                await self.storage.test_mode() is None,
                await self.storage.auth_key() is None,
                await self.storage.user_id() is None,
                await self.storage.is_bot() is None,
            ]
        )

        if session_empty:
            if not self.api_id or not self.api_hash:
                msg = (
                    "The API key is required for new authorizations. "
                    "More info: https://telegramplayground.github.io/pyrogram/start/auth"
                )
                raise AttributeError(
                    msg,
                )

            await self.storage.api_id(self.api_id)

            await self.storage.dc_id(2)
            await self.storage.date(0)

            await self.storage.test_mode(self.test_mode)
            await self.storage.auth_key(
                await Auth(
                    self,
                    await self.storage.dc_id(),
                    await self.storage.test_mode(),
                ).create(),
            )
            await self.storage.user_id(None)
            await self.storage.is_bot(None)
        # Needed for migration from storage v2 to v3
        elif not await self.storage.api_id():
            if self.api_id:
                await self.storage.api_id(self.api_id)
            else:
                while True:
                    try:
                        value = int(
                            await ainput("Enter the api_id part of the API key: ")
                        )

                        if value <= 0:
                            continue

                        confirm = (
                            await ainput(f'Is "{value}" correct? (y/N): ')
                        ).lower()

                        if confirm == "y":
                            await self.storage.api_id(value)
                            break
                    except Exception:
                        pass

    @staticmethod
    def is_excluded(exclude, module) -> bool:
        """Return True if *module* matches an exclude pattern (pyroblack <= 2.7.2)."""
        for e in exclude or []:
            # exclude entries may be (module, funcs) tuples or plain strings
            if isinstance(e, (list, tuple)):
                e = e[0]
            if module == e or str(module).startswith(str(e) + "."):
                return True
        return False

    def load_plugins(self) -> None:
        if self.plugins:
            plugins = self.plugins.copy()

            for option in ["include", "exclude"]:
                if plugins.get(option, []):
                    plugins[option] = [
                        (i.split()[0], i.split()[1:] or None)
                        for i in self.plugins[option]
                    ]
        else:
            return

        if plugins.get("enabled", True):
            root = plugins["root"]
            include = plugins.get("include", [])
            exclude = plugins.get("exclude", [])

            count = 0

            if not include:
                for path in sorted(Path(root.replace(".", "/")).rglob("*.py")):
                    module_path = ".".join((*path.parent.parts, path.stem))
                    if self.is_excluded(exclude, module_path):
                        log.warning(
                            '[%s] [LOAD] Ignoring namespace "%s"',
                            self.name,
                            module_path,
                        )
                        continue
                    module = import_module(module_path)

                    for name in vars(module):
                        # noinspection PyBroadException
                        try:
                            for handler, group in getattr(module, name).handlers:
                                if isinstance(handler, Handler) and isinstance(
                                    group, int
                                ):
                                    self.add_handler(handler, group)

                                    log.info(
                                        f'[{self.name}] [LOAD] {type(handler).__name__}("{name}") in group {group} from "{module_path}"'
                                    )

                                    count += 1
                        except Exception:
                            pass
            else:
                for path, handlers in include:
                    module_path = root + "." + path
                    warn_non_existent_functions = True

                    try:
                        module = import_module(module_path)
                    except ImportError:
                        log.warning(
                            '[%s] [LOAD] Ignoring non-existent module "%s"',
                            self.name,
                            module_path,
                        )
                        continue

                    if "__path__" in dir(module):
                        log.warning(
                            '[%s] [LOAD] Ignoring namespace "%s"',
                            self.name,
                            module_path,
                        )
                        continue

                    if handlers is None:
                        handlers = vars(module).keys()
                        warn_non_existent_functions = False

                    for name in handlers:
                        # noinspection PyBroadException
                        try:
                            for handler, group in getattr(module, name).handlers:
                                if isinstance(handler, Handler) and isinstance(
                                    group, int
                                ):
                                    self.add_handler(handler, group)

                                    log.info(
                                        f'[{self.name}] [LOAD] {type(handler).__name__}("{name}") in group {group} from "{module_path}"'
                                    )

                                    count += 1
                        except Exception:
                            if warn_non_existent_functions:
                                log.warning(
                                    f'[{self.name}] [LOAD] Ignoring non-existent function "{name}" from "{module_path}"'
                                )

            if exclude:
                for path, handlers in exclude:
                    module_path = root + "." + path
                    warn_non_existent_functions = True

                    try:
                        module = import_module(module_path)
                    except ImportError:
                        log.warning(
                            '[%s] [UNLOAD] Ignoring non-existent module "%s"',
                            self.name,
                            module_path,
                        )
                        continue

                    if "__path__" in dir(module):
                        log.warning(
                            '[%s] [UNLOAD] Ignoring namespace "%s"',
                            self.name,
                            module_path,
                        )
                        continue

                    if handlers is None:
                        handlers = vars(module).keys()
                        warn_non_existent_functions = False

                    for name in handlers:
                        # noinspection PyBroadException
                        try:
                            for handler, group in getattr(module, name).handlers:
                                if isinstance(handler, Handler) and isinstance(
                                    group, int
                                ):
                                    self.remove_handler(handler, group)

                                    log.info(
                                        f'[{self.name}] [UNLOAD] {type(handler).__name__}("{name}") from group {group} in "{module_path}"'
                                    )

                                    count -= 1
                        except Exception:
                            if warn_non_existent_functions:
                                log.warning(
                                    f'[{self.name}] [UNLOAD] Ignoring non-existent function "{name}" from "{module_path}"'
                                )

            if count > 0:
                log.info(
                    '[{}] Successfully loaded {} plugin{} from "{}"'.format(
                        self.name, count, "s" if count > 1 else "", root
                    )
                )
            else:
                log.warning('[%s] No plugin loaded from "%s"', self.name, root)

    async def handle_download(self, packet):
        file_id, directory, file_name, in_memory, file_size, progress, progress_args = (
            packet
        )

        os.makedirs(directory, exist_ok=True) if not in_memory else None
        mcfn = re.sub("\\\\", "/", os.path.join(directory, file_name))
        temp_file_path = os.path.abspath(mcfn) + ".temp"
        file = BytesIO() if in_memory else open(temp_file_path, "wb")

        try:
            async for chunk in self.get_file(
                file_id, file_size, 0, 0, progress, progress_args
            ):
                file.write(chunk)
        except BaseException as e:
            if not in_memory:
                file.close()
                os.remove(temp_file_path)

            if isinstance(e, asyncio.CancelledError):
                raise

            return None
        else:
            if in_memory:
                file.name = file_name
                file.seek(0)
                return file
            file.close()
            file_path = os.path.splitext(temp_file_path)[0]
            shutil.move(temp_file_path, file_path)
            return file_path

    @staticmethod
    def _file_location(file_id: FileId):
        """Build the upload.GetFile location object for a decoded FileId.

        Used per download lane — each lane's FileId carries that client's
        own file_reference (references are per-session on Telegram's
        side)."""
        if file_id.file_type == FileType.CHAT_PHOTO:
            if file_id.chat_id > 0:
                peer = raw.types.InputPeerUser(
                    user_id=file_id.chat_id,
                    access_hash=file_id.chat_access_hash,
                )
            elif file_id.chat_access_hash == 0:
                peer = raw.types.InputPeerChat(
                    chat_id=-file_id.chat_id,
                )
            else:
                peer = raw.types.InputPeerChannel(
                    channel_id=utils.get_channel_id(file_id.chat_id),
                    access_hash=file_id.chat_access_hash,
                )
            return raw.types.InputPeerPhotoFileLocation(
                peer=peer,
                photo_id=file_id.media_id,
                big=file_id.thumbnail_source == ThumbnailSource.CHAT_PHOTO_BIG,
            )
        if file_id.file_type == FileType.PHOTO:
            return raw.types.InputPhotoFileLocation(
                id=file_id.media_id,
                access_hash=file_id.access_hash,
                file_reference=file_id.file_reference,
                thumb_size=file_id.thumbnail_size,
            )
        return raw.types.InputDocumentFileLocation(
            id=file_id.media_id,
            access_hash=file_id.access_hash,
            file_reference=file_id.file_reference,
            thumb_size=file_id.thumbnail_size,
        )

    def _get_request_gate(self, dc_id: int, max_slots: int) -> RequestGate:
        """Per-(client, DC) adaptive request limiter. Shared by every
        download on this client so Telegram-side pressure is felt by the
        whole account, not just one stream."""
        gates = self.__dict__.setdefault("_request_gates", {})
        gate = gates.get(dc_id)
        if gate is None or gate.max_slots != max_slots:
            gate = gates[dc_id] = RequestGate(max_slots)
        return gate

    async def get_file(
        self,
        file_id: FileId,
        file_size: int = 0,
        limit: int = 0,
        offset: int = 0,
        progress: Callable | None = None,
        progress_args: tuple = (),
        chunk_size: int = 1024 * 1024,
        aux_sources: list | None = None,
    ) -> AsyncGenerator[bytes, None] | None:
        if (
            chunk_size <= 0
            or chunk_size > 1024 * 1024
            or chunk_size % 4096 != 0
        ):
            msg = "chunk_size must be a multiple of 4096 within (0, 1 MiB]"
            raise ValueError(msg)

        async with self.get_file_semaphore:
            location = self._file_location(file_id)

            current = 0
            total = abs(limit) or (1 << 31) - 1
            offset_bytes = abs(offset) * chunk_size
            _last_progress_time = 0.0

            dc_id = file_id.dc_id

            async def _report_progress(sent: int, total_size: int) -> None:
                if not progress:
                    return
                nonlocal _last_progress_time
                now = time.monotonic()
                if now - _last_progress_time < 0.1:
                    return
                _last_progress_time = now

                async def report() -> None:
                    try:
                        if inspect.iscoroutinefunction(progress):
                            await progress(sent, total_size, *progress_args)
                        else:
                            await self.loop.run_in_executor(
                                self.executor,
                                functools.partial(
                                    progress, sent, total_size, *progress_args
                                ),
                            )
                    except Exception as e:
                        log.warning("Download progress callback error: %s", e)

                asyncio.ensure_future(report())

            # In-flight accounting: every GetFile response materializes a
            # full chunk in RAM, so reservations (chunk_size each) are taken
            # from the process-wide budget before fetching and returned once
            # the chunk leaves our hands. `held` tracks outstanding
            # reservations so the finally below can always balance the books.
            budget = get_download_budget()
            held = [0]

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

            try:
                # Reuse the persistent media pool (same pool as uploads) so a
                # download doesn't pay a full TCP+auth handshake every time.
                pool = await self._get_media_session_pool(dc_id, 1)
                session = pool[0]

                await _acq(chunk_size)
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
                            chunk = r.bytes
                            if not chunk:
                                return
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
                        self.DOWNLOAD_POOL_SIZE,
                        math.ceil((file_size - offset_bytes) / chunk_size) or 1,
                    )

                    # Source lanes: (client, decoded FileId). Extra lanes
                    # spread the GetFile load across bot accounts — each
                    # lane's FileId carries *its own* file_reference
                    # (references are per-session on Telegram's side, so
                    # the caller resolves one per aux client upstream).
                    lane_fids: list = [(self, file_id)]
                    for aux_client, aux_fid in aux_sources or []:
                        if aux_client is None or aux_client is self:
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

                    n_lanes = len(lane_fids)
                    per_lane = max(1, math.ceil(n_parallel / n_lanes))
                    lanes = []
                    for lane_client, lane_fid in lane_fids:
                        lanes.append(
                            (
                                lane_client._file_location(lane_fid),
                                await lane_client._get_media_session_pool(
                                    lane_fid.dc_id, per_lane
                                ),
                                lane_client._get_request_gate(
                                    lane_fid.dc_id, per_lane
                                ),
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

                    async def _worker(i: int) -> None:
                        lane_location, lane_pool, lane_gate = (
                            lanes[i % n_lanes]
                        )
                        s = lane_pool[(i // n_lanes) % len(lane_pool)]
                        while True:
                            try:
                                off = work.get_nowait()
                            except asyncio.QueueEmpty:
                                return

                            # Budget-gated fetch with FloodWait retry. Uses
                            # Session.send (not invoke) so every FloodWait —
                            # not just ones over sleep_threshold — reaches the
                            # lane's RequestGate, which halves its concurrency
                            # and lets the account cool off. The reservation
                            # is released for the sleep so other streams
                            # aren't starved by our rate-limit pause.
                            chunk_data = None
                            budgeted = await _acq_chunk(off, chunk_size)
                            for attempt in range(5):
                                await lane_gate.acquire()
                                try:
                                    with contextlib.suppress(
                                        asyncio.TimeoutError
                                    ):
                                        await asyncio.wait_for(
                                            s.is_started.wait(), 10
                                        )
                                    t0 = time.monotonic()
                                    rr = await s.send(
                                        raw.functions.upload.GetFile(
                                            location=lane_location,
                                            offset=off,
                                            limit=chunk_size,
                                        ),
                                        timeout=30,
                                    )
                                    if not isinstance(
                                        rr, raw.types.upload.File
                                    ):
                                        msg = f"unexpected {type(rr).__name__}"
                                        raise TypeError(msg)
                                except (FloodWait, FloodPremiumWait) as e:
                                    await lane_gate.release(flood=True)
                                    if budgeted:
                                        await _rel(chunk_size)
                                        budgeted = False
                                    if attempt == 4:
                                        raise
                                    wait = min(e.value, 300)
                                    log.warning(
                                        f"[{self.name}] FloodWait {wait}s on "
                                        f"GetFile (offset {off}), retry "
                                        f"{attempt + 1}/4"
                                    )
                                    await asyncio.sleep(wait)
                                    budgeted = await _acq_chunk(
                                        off, chunk_size
                                    )
                                except Exception:
                                    await lane_gate.release()
                                    if budgeted:
                                        await _rel(chunk_size)
                                        budgeted = False
                                    raise
                                else:
                                    await lane_gate.release(
                                        pressure=(
                                            time.monotonic() - t0 > 1.5
                                        )
                                    )
                                    chunk_data = rr.bytes
                                    break

                            received[off] = (chunk_data, budgeted)
                            data_ready.set()

                            if len(chunk_data) < chunk_size:
                                return

                    tasks = [
                        asyncio.ensure_future(_worker(i))
                        for i in range(n_parallel)
                    ]

                    try:
                        while current < total:
                            while offset_bytes not in received:
                                for t in tasks:
                                    if t.done():
                                        exc = t.exception()
                                        if exc and not isinstance(
                                            exc, asyncio.CancelledError
                                        ):
                                            raise exc
                                if all(t.done() for t in tasks):
                                    return
                                await data_ready.wait()
                                data_ready.clear()

                            chunk, budgeted = received.pop(offset_bytes)
                            if budgeted:
                                await _rel(chunk_size)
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

                elif isinstance(r, raw.types.upload.FileCdnRedirect):
                    cdn_session = Session(
                        self,
                        r.dc_id,
                        await Auth(
                            self, r.dc_id, await self.storage.test_mode()
                        ).create(),
                        await self.storage.test_mode(),
                        is_media=True,
                        is_cdn=True,
                    )

                    try:
                        await cdn_session.start()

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
                            decrypted_chunk = await self.loop.run_in_executor(
                                pyrogram.crypto_executor,
                                aes.ctr256_decrypt,
                                chunk,
                                r.encryption_key,
                                bytearray(
                                    r.encryption_iv[:-4]
                                    + (offset_bytes // 16).to_bytes(4, "big"),
                                ),
                            )

                            hashes = await session.invoke(
                                raw.functions.upload.GetCdnFileHashes(
                                    file_token=r.file_token,
                                    offset=offset_bytes,
                                ),
                            )

                            def _check_all_hashes() -> None:
                                for i, h in enumerate(hashes):
                                    cdn_chunk = decrypted_chunk[
                                        h.limit * i : h.limit * (i + 1)
                                    ]
                                    CDNFileHashMismatch.check(
                                        h.hash == sha256(cdn_chunk).digest(),
                                        "h.hash == sha256(cdn_chunk).digest()",
                                    )

                            await self.loop.run_in_executor(
                                pyrogram.crypto_executor,
                                _check_all_hashes,
                            )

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
            except pyrogram.StopTransmission:
                raise
            except Exception as e:
                log.exception(e)
            finally:
                # Balance any reservations still held — buffered chunks never
                # consumed, a fetch in flight at GeneratorExit, etc.
                if held[0] > 0:
                    with contextlib.suppress(Exception):
                        await budget.release(held[0])

    async def iter_download(
        self,
        file_id: FileId,
        offset: int = 0,
        limit: int = 0,
        file_size: int = 0,
        chunk_size: int = 1024 * 1024,
        aux_sources: list | None = None,
    ) -> AsyncGenerator[bytes, None]:
        """Stream a file over an exact byte range.

        Unlike :meth:`get_file` — which works in whole ``chunk_size`` units —
        this accepts byte ``offset``/``limit`` and yields exactly the bytes
        requested, with range edges trimmed. Offsets are aligned internally
        to the 4 KiB grid the Telegram API requires.

        Parameters
        ----------
            file_id (:obj:`~pyrogram.file_id.FileId`):
                Decoded file id object (``FileId.decode(...)``).

            offset (``int``, *optional*):
                Byte offset to start streaming from. Defaults to 0.

            limit (``int``, *optional*):
                Number of bytes to stream. Defaults to 0 (until EOF).

            file_size (``int``, *optional*):
                Total file size in bytes, used to clamp ``limit``.
                Defaults to 0 (unknown).

            chunk_size (``int``, *optional*):
                Size of each internal request in bytes. Must be a multiple
                of 4096 and at most 1 MiB. Defaults to 1 MiB.

            aux_sources (``list``, *optional*):
                Extra ``(Client, file_id)`` lanes for the same file — the
                caller resolves one file reference *per client* upstream.
                Parallel fetch workers spread across all lanes, so one
                bot account doesn't absorb the whole request rate.

        Yields
        ------
            ``memoryview`` slices over the requested byte range.
        """
        if offset < 0:
            msg = "offset must be >= 0"
            raise ValueError(msg)
        if limit < 0:
            msg = "limit must be >= 0"
            raise ValueError(msg)

        base = offset - (offset % chunk_size)
        first_cut = offset - base

        end = offset + limit if limit else None
        if file_size:
            end = min(end, file_size) if end is not None else file_size

        if end is not None and end <= offset:
            return

        n_chunks = (
            math.ceil((end - base) / chunk_size) if end is not None else 0
        )
        remaining = (end - offset) if end is not None else None

        async for chunk in self.get_file(
            file_id,
            file_size=file_size,
            limit=n_chunks,
            offset=base // chunk_size,
            chunk_size=chunk_size,
            aux_sources=aux_sources,
        ):
            view = memoryview(chunk)
            if first_cut:
                if len(view) <= first_cut:
                    first_cut -= len(view)
                    continue
                view = view[first_cut:]
                first_cut = 0
            if remaining is not None and len(view) > remaining:
                view = view[:remaining]
            if not len(view):
                break
            yield view
            if remaining is not None:
                remaining -= len(view)
                if remaining <= 0:
                    return

    def guess_mime_type(self, filename: str) -> str | None:
        return self.mimetypes.guess_type(filename)[0]

    def guess_extension(self, mime_type: str) -> str | None:
        return self.mimetypes.guess_extension(mime_type)

    async def _media_pool_auth_key(self, dc_id: int) -> bytes:
        """Return an already-authorized auth key for media sessions on ``dc_id``.

        Home DC reuses the account key; foreign DCs reuse the key of the
        authorized media session created once by ``inline_session.get_session``
        (which performs the DH exchange plus ExportAuthorization/ImportAuthorization).
        Every pooled connection then clones that key with a fresh session_id —
        one handshake per DC, not one per pool slot.
        """
        if dc_id == await self.storage.dc_id():
            return await self.storage.auth_key()

        from pyrogram.methods.messages.inline_session import get_session

        primary = await get_session(self, dc_id)
        return primary.auth_key

    @contextlib.asynccontextmanager
    async def _media_pool(self, dc_id: int, n: int):
        """Lease the shared media pool for ``dc_id``, sized by total demand.

        Concurrent callers add their demand so the pool is built once to the
        aggregate size (capped by ``MEDIA_POOL_CAP``) instead of being rebuilt
        per transfer.
        """
        self._media_pool_demand[dc_id] = self._media_pool_demand.get(dc_id, 0) + n
        task = asyncio.ensure_future(
            self._get_media_session_pool(
                dc_id, min(self._media_pool_demand[dc_id], self.MEDIA_POOL_CAP)
            )
        )
        task.add_done_callback(lambda t: t.cancelled() or t.exception())

        try:
            yield task
        finally:
            remaining = self._media_pool_demand.get(dc_id, n) - n

            if remaining > 0:
                self._media_pool_demand[dc_id] = remaining
            else:
                self._media_pool_demand.pop(dc_id, None)

    async def _make_media_session(
        self,
        dc_id: int,
        auth_key: bytes | None = None,
        server_address: str | None = None,
        port: int | None = None,
    ) -> Session:
        """Create and fully initialize a media session for a given DC.

        Passing ``auth_key`` clones an already-authorized key (fresh
        ``session_id``, same credential) — the pool fast path. Without it, a
        foreign DC gets a dedicated key via DH exchange followed by
        ExportAuthorization/ImportAuthorization.
        """
        is_current_dc = dc_id == await self.storage.dc_id()
        fresh_key = auth_key is None

        if fresh_key:
            auth_key = (
                await self.storage.auth_key()
                if is_current_dc
                else await Auth(
                    self, dc_id, await self.storage.test_mode()
                ).create()
            )

        session = Session(
            self,
            dc_id,
            auth_key,
            await self.storage.test_mode(),
            is_media=True,
            server_address=server_address,
            port=port,
        )
        await session.start()

        if fresh_key and not is_current_dc:
            for _ in range(3):
                exported_auth = await self.invoke(
                    raw.functions.auth.ExportAuthorization(dc_id=dc_id),
                )
                try:
                    await session.invoke(
                        raw.functions.auth.ImportAuthorization(
                            id=exported_auth.id,
                            bytes=exported_auth.bytes,
                        ),
                    )
                except AuthBytesInvalid:
                    continue
                else:
                    break
            else:
                await session.stop()
                raise AuthBytesInvalid

        return session

    async def _get_media_session_pool(self, dc_id: int, n: int) -> list:
        """Return a pool of at least ``n`` live media sessions for ``dc_id``.

        Sessions are created once and reused across uploads. Dead sessions are
        pruned and replaced; sessions mid-restart are kept (their reconnect is
        already in flight). Missing sessions are created concurrently in small
        batches under ``_session_creation_gate``, all sharing one authorized
        auth key — this is what lets a 12-lane pool spin up in ~one handshake.
        """
        lock = self._media_sessions_locks.setdefault(dc_id, asyncio.Lock())
        async with lock:
            pool = []

            for session in self.media_session_pools.get(dc_id, []):
                if session.is_started.is_set() or session.is_restarting:
                    session.last_used = time.monotonic()
                    pool.append(session)
                else:
                    # Dropping it here puts it out of the reaper's reach; its
                    # socket and tasks must still be torn down.
                    stop_task = self.loop.create_task(session.stop())
                    stop_task.add_done_callback(
                        lambda t: t.cancelled() or t.exception()
                    )

            needed = n - len(pool)

            if needed > 0:
                auth_key = await self._media_pool_auth_key(dc_id)

                while needed > 0:
                    chunk = min(needed, 3)
                    async with self._session_creation_gate:
                        results = await asyncio.gather(
                            *(
                                self._make_media_session(dc_id, auth_key)
                                for _ in range(chunk)
                            ),
                            return_exceptions=True,
                        )

                    failed = [r for r in results if isinstance(r, BaseException)]
                    pool.extend(
                        r for r in results if not isinstance(r, BaseException)
                    )

                    if failed:
                        if not pool:
                            raise failed[0]

                        log.warning(
                            "Media pool for DC %s is short by %d session(s): %s",
                            dc_id,
                            needed - (chunk - len(failed)),
                            str(failed[0]) or type(failed[0]).__name__,
                        )
                        break

                    needed -= chunk

            self.media_session_pools[dc_id] = pool
            return list(pool)


class Cache:
    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.store = {}

    def __getitem__(self, key):
        return self.store.get(key, None)

    def __setitem__(self, key, value) -> None:
        if key in self.store:
            del self.store[key]

        self.store[key] = value

        if len(self.store) > self.capacity:
            for _ in range(self.capacity // 2 + 1):
                del self.store[next(iter(self.store))]

    def __len__(self) -> int:
        return len(self.store)

    def __contains__(self, key) -> bool:
        return key in self.store

    # pyroblack <= 2.7.6 exposed an async lock-guarded interface here
    # (``await cache.get(key)`` / ``await cache.set(key, value)``) before the
    # rebase switched to plain item access. Both are kept: the coroutines wrap
    # the same dict, so the two APIs share one store.
    async def get(self, key, default=None):
        """Deprecated: use ``cache[key]``."""
        value = self.store.get(key, default)
        if key in self.store:
            # Preserve the recency ordering the item interface relies on.
            self.store[key] = self.store.pop(key)
        return value

    async def set(self, key, value) -> None:
        """Deprecated: use ``cache[key] = value``."""
        self[key] = value
