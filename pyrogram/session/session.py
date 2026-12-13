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
import bisect
import contextlib
import logging
import os
import struct
import time
from hashlib import sha1
from io import BytesIO

import pyrogram
from pyrogram import raw, utils
from pyrogram.crypto import mtproto
from pyrogram.errors import (
    AuthKeyDuplicated,
    AuthKeyUnregistered,
    BadMsgNotification,
    FloodPremiumWait,
    FloodWait,
    InternalServerError,
    RPCError,
    SecurityCheckMismatch,
    ServiceUnavailable,
)
from pyrogram.raw.all import layer
from pyrogram.raw.core import FutureSalts, MsgContainer, TLObject

from .internals import MsgFactory, MsgId

log = logging.getLogger(__name__)


def _serialize_file_part(data: TLObject) -> bytes | None:
    """Serialize upload.saveFilePart/saveBigFilePart with struct packing.

    The generic ``TLObject.write()`` round-trip allocates a BytesIO and a
    handful of intermediate frames per call; on a 512 KiB part sent dozens of
    times per second per session that cost is measurable. ``struct.pack`` for
    the fixed header plus the TL ``bytes`` framing inline skips all of it.
    """
    if isinstance(data, raw.functions.upload.SaveBigFilePart):
        header = struct.pack(
            "<Iqii", data.ID, data.file_id, data.file_part, data.file_total_parts
        )
    elif isinstance(data, raw.functions.upload.SaveFilePart):
        header = struct.pack("<Iqi", data.ID, data.file_id, data.file_part)
    else:
        return None

    length = len(data.bytes)

    if length > 253:
        prefix = b"\xfe" + length.to_bytes(3, "little")
        padding = -length % 4
    else:
        prefix = bytes((length,))
        padding = -(length + 1) % 4

    return b"".join((header, prefix, data.bytes, bytes(padding)))


class Result:
    def __init__(self) -> None:
        self.value = None
        self.event = asyncio.Event()


class ConnectionLost:
    """Sentinel stored in pending results when the transport dies.

    Lets ``send()`` tell "the reply never came" apart from "the session was
    torn down": the former retries the request, the latter should first let
    the connection come back.
    """


class Session:
    START_TIMEOUT = 2
    WAIT_TIMEOUT = 15
    # Media requests carry 512 KiB payloads and share a socket with a handful
    # of sibling in-flight parts, so they get a much longer window than the
    # 15s control default before being declared timed out (wzgram).
    MEDIA_WAIT_TIMEOUT = int(os.environ.get("PYROBLACK_MEDIA_TIMEOUT", 60))
    SLEEP_THRESHOLD = 10
    MAX_RETRIES = 10
    ACKS_THRESHOLD = 10
    PING_INTERVAL = 5
    STORED_MSG_IDS_MAX_SIZE = 1000 * 2
    MAX_SKEW_AHEAD = 30
    MAX_SKEW_BEHIND = 300
    MAX_SKEW_BREACHES = 3
    # Concurrent packet handlers per session and in-flight invokes per media
    # session — bounds memory and keeps one loaded lane from stacking an
    # unbounded number of pending requests.
    MAX_INFLIGHT_PACKETS = int(os.environ.get("PYROBLACK_MAX_INFLIGHT_PACKETS", 16))
    MAX_INFLIGHT_MEDIA = int(os.environ.get("PYROBLACK_MAX_INFLIGHT_MEDIA", 6))
    MAX_PENDING_UPDATES = int(os.environ.get("PYROBLACK_MAX_PENDING_UPDATES", 256))
    FUTURE_SALTS_COUNT = 64
    FUTURE_SALTS_THRESHOLD = 60
    FUTURE_SALTS_INTERVAL = 60
    # Below this size crypto runs inline on the loop: a thread hand-off costs a
    # flat ~100us while decrypting a small packet costs microseconds. Only used
    # when the native MTProto pack/unpack is available — the pure-Python IGE is
    # never allowed to stall the loop.
    INLINE_CRYPTO_MAX = int(os.environ.get("PYROBLACK_INLINE_CRYPTO_MAX", 32 * 1024))

    # pyroblack <= 2.7.6 tuning knobs. ``start()`` now uses exponential backoff
    # instead of the fixed reconnect window these described, so RECONNECT_THRESHOLD
    # and RE_START_RANGE are advisory only; RECONN_TIMEOUT still bounds how long
    # ``stop()`` waits for the ping/receive tasks to wind down.
    RECONN_TIMEOUT = 5
    RECONNECT_THRESHOLD = 13
    RE_START_RANGE = range(4)

    TRANSPORT_ERRORS = {
        404: "auth key not found",
        429: "transport flood",
        444: "invalid DC",
    }

    CUR_ALWD_INNR_QRYS = (
        raw.functions.InvokeWithoutUpdates,
        raw.functions.InvokeWithTakeout,
        raw.functions.InvokeWithBusinessConnection,
    )

    def __init__(
        self,
        client: pyrogram.Client,
        dc_id: int,
        auth_key: bytes,
        test_mode: bool,
        is_media: bool = False,
        is_cdn: bool = False,
        server_address: str | None = None,
        port: int | None = None,
    ) -> None:
        self.client = client
        self.dc_id = dc_id
        self.auth_key = auth_key
        self.test_mode = test_mode
        self.is_media = is_media
        self.is_cdn = is_cdn
        self.server_address = server_address
        self.port = port

        self.connection = None

        self.auth_key_id = sha1(auth_key).digest()[-8:]

        self.session_id = os.urandom(8)
        self.msg_factory = MsgFactory()

        self.salt = 0
        self.salt_valid_until = 0.0
        self.future_salts = []
        self._future_salts_requested_at = 0.0

        self.pending_acks = set()

        self.results = {}

        self.stored_msg_ids = []

        self._handler_lock = asyncio.Lock()
        self._packet_tasks = set()
        self._packet_semaphore = asyncio.Semaphore(Session.MAX_INFLIGHT_PACKETS)
        self._update_semaphore = asyncio.Semaphore(1)
        self._pending_updates = 0
        self._dropped_updates = 0
        self._invoke_semaphore = (
            asyncio.Semaphore(Session.MAX_INFLIGHT_MEDIA) if is_media else None
        )

        self.ping_task = None
        self.ping_task_event = asyncio.Event()

        self.network_task = None

        # Restart coordination (ported from wzgram's proven model):
        #   _restart_lock  — only one restart runs at a time
        #   _restart_done  — concurrent callers await the in-progress restart
        #                    instead of each spawning their own or timing out
        self._restart_lock = asyncio.Lock()
        self._restart_done = asyncio.Event()
        self._restart_done.set()

        self._skew_breaches = 0
        self._msg_id_floor = 0

        self.is_started = asyncio.Event()
        self.instant_stop = False

        # Lifecycle bookkeeping for ``_wait_started``: an invoke that arrives
        # while a (re)start is in flight waits for it instead of writing into
        # a dead socket, and re-raises the real start error when it fails.
        self._start_exc = None
        self._start_active = False
        self._start_completed = asyncio.Event()
        self._start_completed.set()
        self._closed = False

        self.last_packet_received = 0.0
        self.last_used = time.monotonic()
        self.recovery_stats = {
            "restarts": 0,
            "start_failures": 0,
            "transport_failures": 0,
            "fatal_auth_failures": 0,
            "last_error": None,
        }

    @property
    def backpressure_stats(self) -> dict:
        return {
            "pending_update_batches": self._pending_updates,
            "dropped_update_batches": self._dropped_updates,
            "pending_packets": len(self._packet_tasks),
            "inflight_requests": len(self.results),
            "restarts": self.recovery_stats["restarts"],
            "start_failures": self.recovery_stats["start_failures"],
            "transport_failures": self.recovery_stats["transport_failures"],
            "fatal_auth_failures": self.recovery_stats["fatal_auth_failures"],
            "last_error": self.recovery_stats["last_error"],
        }

    @property
    def is_restarting(self) -> bool:
        return self._restart_lock.locked() or self._start_active

    async def start(self) -> None:
        if self._closed or self.instant_stop:
            return

        self.instant_stop = False  # reset
        self._start_exc = None
        self._start_active = True
        self._start_completed.clear()

        attempts = 0

        try:
            while True:
                attempts += 1

                if self._closed:
                    return

                connect_kwargs = {
                    "mode": getattr(self.client, "connection_mode", 1),
                    "crypto_executor": pyrogram.crypto_executor,
                    "loop": self.client.loop,
                    "protocol_factory": getattr(self.client, "protocol_factory", None),
                }
                if (
                    self.server_address is not None
                    and self.port is not None
                    and attempts == 1
                ):
                    connect_kwargs["server_address"] = self.server_address
                    connect_kwargs["port"] = self.port
                else:
                    address, port = self.client._get_dc_endpoint(
                        self.dc_id,
                        test_mode=self.test_mode,
                        ipv6=self.client.ipv6,
                        media=self.is_media,
                        cdn=self.is_cdn,
                        attempt=attempts - 1,
                    )
                    connect_kwargs["server_address"] = address
                    connect_kwargs["port"] = port

                connection = self.client.connection_factory(
                    self.dc_id,
                    self.test_mode,
                    self.client.ipv6,
                    self.client.proxy,
                    self.is_media,
                    **connect_kwargs,
                )

                try:
                    await connection.connect()
                    # Publish the transport only after the TCP handshake has
                    # completed; callers must never observe a half-open socket.
                    self.connection = connection

                    self.network_task = self.client.loop.create_task(
                        self.network_worker()
                    )

                    await self.send(
                        raw.functions.Ping(ping_id=0), timeout=self.START_TIMEOUT
                    )

                    if not self.is_cdn:
                        config = await self.send(
                            raw.functions.InvokeWithLayer(
                                layer=layer,
                                query=raw.functions.InitConnection(
                                    api_id=await self.client.storage.api_id(),
                                    app_version=self.client.app_version,
                                    device_model=self.client.device_model,
                                    system_version=self.client.system_version,
                                    system_lang_code=self.client.lang_code,
                                    lang_code=self.client.lang_code,
                                    lang_pack="",  # "langPacks are for official apps only"
                                    query=raw.functions.help.GetConfig(),
                                    proxy=raw.types.InputClientProxy(
                                        address=self.client._un_docu_gnihts[0],
                                        port=self.client._un_docu_gnihts[1],
                                    )
                                    if len(self.client._un_docu_gnihts) == 3
                                    else None,
                                    params=self.client._un_docu_gnihts[2]
                                    if len(self.client._un_docu_gnihts) == 3
                                    else (self.client.init_params or None),
                                ),
                            ),
                            timeout=self.START_TIMEOUT,
                        )
                        if isinstance(config, raw.types.Config):
                            self.client._set_dc_options(
                                config.dc_options, config.expires
                            )

                    self.ping_task = self.client.loop.create_task(self.ping_worker())

                    log.info(f"Session initialized: Layer {layer}")
                    log.info(
                        f"Device: {self.client.device_model} - {self.client.app_version}"
                    )
                    log.info(
                        f"System: {self.client.system_version} ({self.client.lang_code.upper()})"
                    )

                except AuthKeyDuplicated as e:
                    self._start_exc = e
                    self.recovery_stats["fatal_auth_failures"] += 1
                    self.recovery_stats["last_error"] = type(e).__name__
                    await self._stop()
                    raise
                except (OSError, TimeoutError, RPCError) as e:
                    self.recovery_stats["start_failures"] += 1
                    self.recovery_stats["last_error"] = type(e).__name__
                    await self._stop()
                    if attempts >= self.MAX_RETRIES:
                        self._start_exc = e
                        log.warning(
                            "Session start failed after %d attempts, giving up",
                            attempts,
                        )
                        raise
                    backoff = min(2 ** (attempts - 1), 30)
                    log.debug(
                        "Session start attempt %d/%d failed, retrying in %ds",
                        attempts,
                        self.MAX_RETRIES,
                        backoff,
                    )
                    await asyncio.sleep(backoff)
                except Exception as e:
                    self._start_exc = e
                    await self._stop()
                    raise
                else:
                    break

            if self._closed:
                await self._stop()
                return

            self.is_started.set()

            log.info("Session started")
        finally:
            self._start_active = False
            self._start_completed.set()

        if not self.is_media and callable(
            getattr(self.client, "connect_handler", None)
        ):
            try:
                await self.client.connect_handler(self.client, self)
            except Exception as e:
                log.error(e, exc_info=True)

    async def stop(self, restart: bool = False) -> None:
        # *restart* accepted for pyroblack <= 2.7.6 call sites. It used to
        # short-circuit the teardown when a restart was about to re-start the
        # session; the coordinated ``restart()`` below makes that unnecessary,
        # so the flag is accepted and ignored.
        del restart

        self._closed = True

        await self._stop()

    async def _stop(self) -> None:
        """Tear down the connection without marking the session closed.

        ``restart()`` goes through here so a restarted session stays usable;
        only the public ``stop()`` seals the session for good.
        """
        self.is_started.clear()

        self.stored_msg_ids.clear()
        self._msg_id_floor = 0

        self.ping_task_event.set()

        if self.ping_task is not None:
            try:
                await self.ping_task
            except (Exception, asyncio.CancelledError):
                pass

        self.ping_task_event.clear()

        if self.network_task and self.network_task is not asyncio.current_task():
            self.network_task.cancel()
            try:
                await self.network_task
            except (Exception, asyncio.CancelledError):
                pass

        for task in list(self._packet_tasks):
            task.cancel()
        if self._packet_tasks:
            await asyncio.gather(*self._packet_tasks, return_exceptions=True)
            self._packet_tasks.clear()

        if self.connection:
            await self.connection.close()
            self.connection = None

        # Wake every in-flight request so it re-checks state (and retries via
        # invoke) instead of hanging until its own timeout.
        self._fail_pending()

        if not self.is_media and callable(self.client.disconnect_handler):
            try:
                await self.client.disconnect_handler(self.client)
            except Exception as e:
                log.error(e, exc_info=True)

        log.info("Session stopped")

    def _fail_pending(self, value=ConnectionLost) -> None:
        for result in self.results.values():
            if result.value is None:
                result.value = value
            result.event.set()

    async def restart(self, stop: bool | None = None, **kwargs) -> None:
        # Coordinated restart: the first caller performs the restart; any other
        # caller that arrives while it's running simply waits for it to finish
        # rather than kicking off a competing restart or timing out on a lock.
        # *stop* accepted for pyroblack <= 2.7.2 call sites (ignored).
        del stop, kwargs

        if self._closed:
            return

        if self._restart_lock.locked():
            await self._restart_done.wait()
            return

        async with self._restart_lock:
            self._restart_done.clear()
            self.recovery_stats["restarts"] += 1
            try:
                await self._stop()

                if self._closed:
                    return

                if getattr(self.client.storage, "conn", True) is None:
                    await self.client.storage.open()
                await self.start()
            finally:
                self._restart_done.set()

    async def _handle_packet_wrapper(self, packet) -> None:
        task = asyncio.current_task()
        self._packet_tasks.add(task)
        try:
            await self.handle_packet(packet)
        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("Error handling packet")
        finally:
            self._packet_tasks.discard(task)

    async def handle_packet(self, packet) -> None:
        try:
            # Split the work across the executor boundary (ported from wzgram):
            # the crypto half (auth_key_id / msg_key / session_id verification +
            # AES-IGE) runs in the crypto executor with the GIL released, while
            # the TL deserialization runs back here on the event loop. Small
            # packets stay inline when the native codec is loaded — a thread
            # hand-off costs ~100us flat, more than decrypting them does.
            if (
                len(packet) <= Session.INLINE_CRYPTO_MAX
                and mtproto.HAS_NATIVE_MTPROTO
            ):
                decrypted = mtproto.decrypt(
                    packet,
                    self.session_id,
                    self.auth_key,
                    self.auth_key_id,
                )
            else:
                decrypted = await self.client.loop.run_in_executor(
                    pyrogram.crypto_executor,
                    mtproto.decrypt,
                    packet,
                    self.session_id,
                    self.auth_key,
                    self.auth_key_id,
                )

            data = mtproto.parse(*decrypted)
        except SecurityCheckMismatch:
            return
        except ValueError as e:
            log.warning("Ignoring unknown constructor from server: %s", e)
            return

        self.last_packet_received = time.monotonic()

        messages = data.body.messages if isinstance(data.body, MsgContainer) else [data]

        # Call log.debug twice because calling it once by appending "data" to the previous string (i.e. f"Kind: {data}")
        # will cause "data" to be evaluated as string every time instead of only when debug is actually enabled.
        log.debug("Received:")
        log.debug(data)

        for msg in messages:
            if msg.seq_no % 2 != 0:
                async with self._handler_lock:
                    if msg.msg_id not in self.pending_acks:
                        self.pending_acks.add(msg.msg_id)

            is_bad_notification = isinstance(
                msg.body,
                (raw.types.BadMsgNotification, raw.types.BadServerSalt),
            )

            # The server just told us the salt — adopt it immediately so the
            # next send doesn't have to fail first to learn it (wzgram).
            if isinstance(msg.body, raw.types.BadServerSalt):
                self.salt = msg.body.new_server_salt

            rejected = is_bad_notification and msg.body.error_code in (16, 17)

            async with self._handler_lock:
                # Codes 16/17 mean our msg_id stream drifted off the server's
                # clock: slide onto its timeline (and reset the monotonic floor
                # if our ids were rejected outright).
                if rejected or not self.stored_msg_ids:
                    MsgId.sync(msg.msg_id, rejected)

                if len(self.stored_msg_ids) > Session.STORED_MSG_IDS_MAX_SIZE:
                    cut = Session.STORED_MSG_IDS_MAX_SIZE // 2
                    self._msg_id_floor = self.stored_msg_ids[cut - 1]
                    del self.stored_msg_ids[:cut]

                replayed = None
                skew = None

                if self.stored_msg_ids:
                    if msg.msg_id <= self._msg_id_floor:
                        replayed = "The msg_id is below the replay window"
                    else:
                        index = bisect.bisect_left(self.stored_msg_ids, msg.msg_id)

                        if (
                            index < len(self.stored_msg_ids)
                            and self.stored_msg_ids[index] == msg.msg_id
                        ):
                            replayed = (
                                "The msg_id is equal to any of the stored values"
                            )

                    if replayed is None and not is_bad_notification:
                        time_diff = (msg.msg_id >> 32) - MsgId.now()

                        if (
                            time_diff > Session.MAX_SKEW_AHEAD
                            or time_diff < -Session.MAX_SKEW_BEHIND
                        ):
                            skew = time_diff

                if replayed is not None:
                    log.debug("Discarding message: %s", replayed)
                    continue

                if skew is not None:
                    self._skew_breaches += 1

                    log.debug(
                        "Discarding message %ss out of step (%s/%s)",
                        int(skew),
                        self._skew_breaches,
                        Session.MAX_SKEW_BREACHES,
                    )

                    if self._skew_breaches >= Session.MAX_SKEW_BREACHES:
                        self._skew_breaches = 0
                        MsgId.sync(msg.msg_id)

                        log.warning(
                            "Client clock is %ss out of step with the server; "
                            "time offset resynchronised to %.1fs",
                            int(skew),
                            MsgId.time_offset,
                        )

                    continue

                self._skew_breaches = 0
                bisect.insort(self.stored_msg_ids, msg.msg_id)

            if isinstance(
                msg.body, (raw.types.MsgDetailedInfo, raw.types.MsgNewDetailedInfo)
            ):
                self.pending_acks.add(msg.body.answer_msg_id)
                continue

            if isinstance(msg.body, raw.types.NewSessionCreated):
                self.salt = msg.body.server_salt
                continue

            msg_id = None

            if is_bad_notification:
                msg_id = msg.body.bad_msg_id
            elif isinstance(msg.body, (FutureSalts, raw.types.RpcResult)):
                msg_id = msg.body.req_msg_id
            elif isinstance(msg.body, raw.types.Pong):
                msg_id = msg.body.msg_id
            elif self.client is not None:
                self._schedule_update(msg.body)

            if msg_id in self.results:
                self.results[msg_id].value = getattr(msg.body, "result", msg.body)
                self.results[msg_id].event.set()

        ack_ids = None
        if len(self.pending_acks) >= self.ACKS_THRESHOLD:
            ack_ids = list(self.pending_acks)
            self.pending_acks.clear()

        if ack_ids:
            log.debug(f"Send {len(ack_ids)} acks")

            try:
                await self.send(raw.types.MsgsAck(msg_ids=ack_ids), False)
            except (OSError, TimeoutError):
                pass

    def _current_salt(self, server_time: float) -> int:
        """Return the salt valid now, promoting cached future salts."""
        while self.future_salts and self.future_salts[0].valid_since <= server_time:
            salt = self.future_salts.pop(0)
            self.salt = salt.salt
            self.salt_valid_until = salt.valid_until
        return self.salt

    async def _update_future_salts(self) -> None:
        server_time = MsgId.now()

        if server_time - self._future_salts_requested_at < self.FUTURE_SALTS_INTERVAL:
            return

        self._current_salt(server_time)

        if (
            self.future_salts
            and self.salt_valid_until - server_time > self.FUTURE_SALTS_THRESHOLD
        ):
            return

        self._future_salts_requested_at = server_time
        future_salts = await self.send(
            raw.functions.GetFutureSalts(num=self.FUTURE_SALTS_COUNT),
            timeout=self.START_TIMEOUT,
        )
        self.future_salts = sorted(
            future_salts.salts, key=lambda salt: salt.valid_since
        )

    async def ping_worker(self) -> None:
        log.info("PingTask started")

        while True:
            try:
                await asyncio.wait_for(self.ping_task_event.wait(), self.PING_INTERVAL)
            except asyncio.TimeoutError:
                pass
            else:
                break

            with contextlib.suppress(OSError, TimeoutError, RPCError):
                await self.send(
                    raw.functions.PingDelayDisconnect(
                        ping_id=0,
                        disconnect_delay=self.WAIT_TIMEOUT + 10,
                    ),
                    False,
                )

                # handle_packet only flushes once ACKS_THRESHOLD of them pile
                # up, so a link that goes quiet below that mark leaves them
                # owed — and the server keeps re-delivering the updates they
                # belong to for as long as the client runs.
                await self.flush_acks()

            try:
                await self._update_future_salts()
            except (OSError, TimeoutError, RPCError) as e:
                log.debug(
                    "Could not refresh future salts: %s: %s", type(e).__name__, e
                )

        log.info("PingTask stopped")

    async def flush_acks(self) -> None:
        """Send whatever acks are owed, however few."""
        async with self._handler_lock:
            if not self.pending_acks:
                return

            ack_ids = list(self.pending_acks)
            self.pending_acks.clear()

        log.debug("Sending %s acks", len(ack_ids))

        await self.send(raw.types.MsgsAck(msg_ids=ack_ids), False)


    def _schedule_update(self, body) -> None:
        if self._pending_updates >= Session.MAX_PENDING_UPDATES:
            self._dropped_updates += 1

            if self._dropped_updates == 1:
                log.warning(
                    "Dropping %s: %s update batches are already waiting for handlers",
                    type(body).__name__,
                    self._pending_updates,
                )
            return

        task = utils.run_in_background(self._run_update(body), self.client.loop)
        self._pending_updates += 1
        task.add_done_callback(self._update_done)

    def _update_done(self, _task: asyncio.Task) -> None:
        self._pending_updates -= 1

        if (
            self._dropped_updates
            and self._pending_updates <= Session.MAX_PENDING_UPDATES // 2
        ):
            log.warning(
                "Dropped %s update batches while handlers were busy",
                self._dropped_updates,
            )
            self._dropped_updates = 0

    async def _run_update(self, body) -> None:
        async with self._update_semaphore:
            await self.client.handle_updates(body)

    async def recv_worker(self):
        """Alias of :meth:`network_worker` (pyroblack <= 2.7.2 name)."""
        return await self.network_worker()

    async def network_worker(self) -> None:
        log.info("NetworkTask started")

        while True:
            try:
                packet = await self.connection.recv()
            except TimeoutError:
                # Idle socket at a packet boundary: quiet link, keep reading.
                log.debug("Socket read timed out, continuing")
                continue
            except Exception as e:
                if self.instant_stop or self._closed:
                    break

                # Wake in-flight sends fast so they retry on the restarted
                # session instead of waiting out their own timeouts.
                self._fail_pending(
                    ConnectionResetError(str(e) or type(e).__name__)
                )

                if self.is_started.is_set():
                    utils.run_in_background(self.restart(), self.client.loop)

                break

            if packet is None or len(packet) == 4:
                if packet:
                    error_code = -int.from_bytes(packet, "little", signed=True)
                    reason = self.TRANSPORT_ERRORS.get(error_code, "unknown error")
                    log.warning(f"Server sent transport error: {reason}")

                    if error_code == 404:
                        # Reconnecting with an unknown auth key can never succeed;
                        # classify it as fatal instead of restarting forever.
                        error = AuthKeyUnregistered()
                        self._start_exc = error
                        self.recovery_stats["fatal_auth_failures"] += 1
                        self.recovery_stats["last_error"] = type(error).__name__
                        self._fail_pending(error)
                        await self.stop()
                        break

                    self.recovery_stats["transport_failures"] += 1
                    self.recovery_stats["last_error"] = f"TransportError{error_code}"
                    self._fail_pending(
                        ConnectionResetError(f"Transport error: {reason}")
                    )
                else:
                    self._fail_pending(
                        ConnectionResetError("Connection closed by the server")
                    )

                if self.instant_stop or self._closed:
                    break

                if self.is_started.is_set():
                    utils.run_in_background(self.restart(), self.client.loop)

                break

            if self.instant_stop or self._closed:
                continue

            await self._packet_semaphore.acquire()

            if self.instant_stop or self._closed:
                self._packet_semaphore.release()
                break

            task = self.client.loop.create_task(self._handle_packet_wrapper(packet))
            task.add_done_callback(lambda _t: self._packet_semaphore.release())

        log.info("NetworkTask stopped")

    async def send(
        self,
        data: TLObject,
        wait_response: bool = True,
        timeout: float = WAIT_TIMEOUT,
        retry: int = 0,
    ):
        if (
            self.connection is None
            or self.connection.protocol is None
            or not self.connection.protocol.is_connected
        ):
            raise OSError("Connection is not established")

        serialized = _serialize_file_part(data)
        if serialized is None:
            serialized = data.write()

        # The precomputed length keeps msg_factory from serializing the body a
        # second time through ``len(body)``.
        message = self.msg_factory(data, len(serialized))
        msg_id = message.msg_id
        salt = self._current_salt(MsgId.now())

        if wait_response:
            self.results[msg_id] = Result()

        # Call log.debug twice because calling it once by appending "data" to the previous string (i.e. f"Kind: {data}")
        # will cause "data" to be evaluated as string every time instead of only when debug is actually enabled.
        log.debug("Sent:")
        log.debug(message)

        delivered = False

        try:
            if (
                len(serialized) <= Session.INLINE_CRYPTO_MAX
                and mtproto.HAS_NATIVE_MTPROTO
            ):
                payload = mtproto.pack_serialized(
                    msg_id,
                    message.seq_no,
                    serialized,
                    salt,
                    self.session_id,
                    self.auth_key,
                    self.auth_key_id,
                )
            else:
                payload = await self.client.loop.run_in_executor(
                    pyrogram.crypto_executor,
                    mtproto.pack_serialized,
                    msg_id,
                    message.seq_no,
                    serialized,
                    salt,
                    self.session_id,
                    self.auth_key,
                    self.auth_key_id,
                )

            try:
                # Bound the socket write itself: a wedged TCP buffer otherwise
                # parks the worker until the kernel gives up — far past any
                # request timeout the caller asked for.
                await asyncio.wait_for(
                    self.connection.send(payload),
                    timeout=timeout or self.WAIT_TIMEOUT,
                )
            except asyncio.TimeoutError:
                raise TimeoutError("Request send timed out")

            delivered = True
        finally:
            if wait_response and not delivered:
                self.results.pop(msg_id, None)

        if wait_response:
            try:
                try:
                    await asyncio.wait_for(self.results[msg_id].event.wait(), timeout)
                except asyncio.TimeoutError:
                    pass
            finally:
                result = self.results.pop(msg_id, None)
                result = result.value if result is not None else None

            if result is ConnectionLost:
                raise ConnectionResetError("Connection lost while awaiting a response")
            if isinstance(result, (AuthKeyUnregistered, AuthKeyDuplicated)):
                raise result
            if isinstance(result, BaseException):
                raise ConnectionResetError(str(result))
            if result is None:
                raise TimeoutError("Request timed out")
            if isinstance(result, raw.types.RpcError):
                if isinstance(data, Session.CUR_ALWD_INNR_QRYS):
                    data = data.query

                RPCError.raise_it(result, type(data))
            elif isinstance(result, raw.types.BadMsgNotification):
                # Clock skew / msg_id race. ``MsgId.sync`` already ran when the
                # notification was received, so a retry carries a fresh,
                # server-aligned id (wzgram). Raising immediately used to abort
                # healthy transfers on transient BadMsg.
                if retry > 1:
                    raise BadMsgNotification(result.error_code)
                return await self.send(data, wait_response, timeout, retry + 1)
            elif isinstance(result, raw.types.BadServerSalt):
                if retry > 3:
                    raise BadMsgNotification(result.error_code)
                self.salt = result.new_server_salt
                return await self.send(data, wait_response, timeout, retry + 1)
            else:
                return result
        return None

    async def _wait_started(self) -> None:
        """Block until the session is usable, driving a restart if needed."""
        if self._start_active:
            await self._start_completed.wait()

        if self._closed or self.instant_stop:
            msg = "Session is stopped"
            raise ConnectionError(msg)

        if not self.is_started.is_set():
            await self.restart()

        if not self.is_started.is_set() and self._start_exc is not None:
            raise self._start_exc

    async def invoke(
        self,
        query: TLObject,
        retries: int = MAX_RETRIES,
        timeout: float = WAIT_TIMEOUT,
        sleep_threshold: float = SLEEP_THRESHOLD,
    ):
        self.last_used = time.monotonic()

        if self._invoke_semaphore is None:
            return await self._invoke(query, retries, timeout, sleep_threshold)

        async with self._invoke_semaphore:
            return await self._invoke(query, retries, timeout, sleep_threshold)

    async def _invoke(
        self,
        query: TLObject,
        retries: int,
        timeout: float,
        sleep_threshold: float,
    ):
        if self.instant_stop or self._closed:
            msg = "Client was stopped"
            raise ConnectionError(msg)

        # sleep_threshold=0 is meaningful to media callers: every FloodWait
        # must surface so the upload pacer can see it. All other thresholds
        # still get raised to the client-wide floor.
        if sleep_threshold != 0:
            sleep_threshold = max(sleep_threshold, self.client.sleep_threshold)

        flood_budget = sleep_threshold * Session.MAX_RETRIES
        slept = 0.0
        retries = max(1, retries)
        attempt = 0

        if isinstance(query, Session.CUR_ALWD_INNR_QRYS):
            inner_query = query.query
        else:
            inner_query = query

        query_name = ".".join(inner_query.QUALNAME.split(".")[1:])

        while retries > 0:
            if self.instant_stop or self._closed:
                msg = "Client was stopped"
                raise ConnectionError(msg)

            # Wait until the session is up; if a restart is in progress this
            # rides it out (or drives one itself) rather than writing into a
            # dead socket.
            if not self.is_started.is_set():
                await self._wait_started()

            try:
                return await self.send(query, timeout=timeout)
            except (FloodWait, FloodPremiumWait) as e:
                amount = e.value

                if amount > sleep_threshold >= 0:
                    raise

                if sleep_threshold >= 0 and slept + amount > flood_budget:
                    raise

                slept += amount

                log.warning(
                    f"[{self.client.name}] Waiting for {amount} seconds before continuing "
                    f'(required by "{query_name}")'
                )

                await asyncio.sleep(amount)
            except (
                OSError,
                TimeoutError,
                InternalServerError,
                ServiceUnavailable,
            ) as e:
                if self.instant_stop or self._closed:
                    msg = "Client was stopped"
                    raise ConnectionError(msg)

                # Non-retryable server-side conditions: surface immediately.
                if (
                    isinstance(e, InternalServerError)
                    and getattr(e, "code", 0) == 500
                    and (getattr(e, "ID", None) or getattr(e, "NAME", None))
                    in [
                        "HISTORY_GET_FAILED",
                        "PERSISTENT_TIMESTAMP_OUTDATED",
                    ]
                ):
                    if callable(self.client.invoke_err_handler):
                        with contextlib.suppress(Exception):
                            await self.client.invoke_err_handler(self.client, e)
                    raise e from None

                retries -= 1
                if retries == 0:
                    if callable(self.client.invoke_err_handler):
                        with contextlib.suppress(Exception):
                            await self.client.invoke_err_handler(self.client, e)
                    raise

                attempt += 1

                (log.warning if retries < 2 else log.info)(
                    f'[{Session.MAX_RETRIES - retries}] Retrying "{query_name}" due to {str(e) or repr(e)}'
                )

                if callable(self.client.invoke_err_handler):
                    with contextlib.suppress(Exception):
                        await self.client.invoke_err_handler(self.client, e)

                # Recovery by failure class (wzgram): a torn-down session is
                # already restarting, so brief it; server errors and live-link
                # timeouts get an exponential backoff; anything else means the
                # connection itself is suspect — rebuild it.
                if isinstance(e, ConnectionResetError):
                    await asyncio.sleep(0.1)
                elif isinstance(e, (InternalServerError, ServiceUnavailable)) or (
                    isinstance(e, TimeoutError)
                    and time.monotonic() - self.last_packet_received
                    < self.WAIT_TIMEOUT
                ):
                    await asyncio.sleep(min(2 ** (attempt - 1), 30))
                else:
                    await self.restart()

        msg = "Exceeded maximum number of retries"
        raise TimeoutError(msg)
