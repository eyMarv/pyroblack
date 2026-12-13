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
import logging

from pyrogram.session.internals import DataCenter

from .transport import *

log = logging.getLogger(__name__)

_DEFAULT_MAX_RETRIES = 3


class Connection:
    MAX_RETRIES = _DEFAULT_MAX_RETRIES

    # pyroblack <= 2.7.6 called this MAX_CONNECTION_ATTEMPTS; applications that
    # tuned reconnect behaviour assigned to it. Kept as a second knob: whichever
    # of the two was moved away from the default wins (see ``_max_attempts``).
    MAX_CONNECTION_ATTEMPTS = _DEFAULT_MAX_RETRIES

    MODES = {
        0: TCPFull,
        1: TCPAbridged,
        2: TCPIntermediate,
        3: TCPAbridgedO,
        4: TCPIntermediateO,
    }

    def __init__(
        self,
        dc_id: int,
        test_mode: bool,
        ipv6: bool,
        proxy: dict,
        media: bool = False,
        mode: int = 3,
        crypto_executor=None,
        loop: asyncio.AbstractEventLoop | None = None,
        protocol_factory=None,
        server_address: str | None = None,
        port: int | None = None,
        **kwargs,
    ) -> None:
        self.dc_id = dc_id
        self.test_mode = test_mode
        self.ipv6 = ipv6
        self.proxy = proxy
        self.media = media
        # An explicit address pins this connection to a specific DC edge — the
        # media-session pool uses it to clone its primary session's endpoint
        # instead of re-resolving through the static DataCenter table.
        if server_address and port:
            self.address = (server_address, port)
        else:
            self.address = DataCenter(dc_id, test_mode, ipv6, media)
        self.mode = protocol_factory or self.MODES.get(mode, TCPAbridged)
        if proxy and proxy.get("scheme", "").lower() in {"mtproxy", "web"}:
            # A stock MTProxy expects obfuscated2 framing; the secret selects
            # both the keys and whether padded-intermediate frames are required.
            from .transport.tcp.tcp_mtproxy_abridged import mtproxy_uses_random_padding

            self.mode = (
                TCPMTProxyPaddedIntermediate
                if mtproxy_uses_random_padding(proxy.get("secret", ""))
                else TCPMTProxyAbridged
            )
        self.crypto_executor = crypto_executor
        self.loop = loop

        self.protocol = None  # type: TCP

    @classmethod
    def _max_attempts(cls) -> int:
        """Reconcile ``MAX_RETRIES`` with the legacy ``MAX_CONNECTION_ATTEMPTS``."""
        retries = cls.MAX_RETRIES
        legacy = cls.MAX_CONNECTION_ATTEMPTS
        if legacy != _DEFAULT_MAX_RETRIES and retries == _DEFAULT_MAX_RETRIES:
            return legacy
        return retries

    async def connect(self) -> None:
        for _i in range(self._max_attempts()):
            self.protocol = self.mode(
                self.ipv6,
                self.proxy,
                self.crypto_executor,
                self.loop,
            )
            shifted_dc_id = self.dc_id + (10000 if self.test_mode else 0)
            self.protocol.dc_id = -shifted_dc_id if self.media else shifted_dc_id

            try:
                log.info("Connecting...")
                await self.protocol.connect(self.address)
            except OSError as e:
                log.warning(f"Unable to connect due to network issues: {e}")
                await self.protocol.close()
                await asyncio.sleep(1)
            else:
                log.info(
                    "Connected! {} DC{}{} - IPv{} - {}".format(
                        "Test" if self.test_mode else "Production",
                        self.dc_id,
                        " (media)" if self.media else "",
                        "6" if self.ipv6 else "4",
                        self.mode.__name__,
                    ),
                )
                break
        else:
            log.warning("Connection failed! Trying again...")
            raise TimeoutError

    async def close(self) -> None:
        if self.protocol is None:
            return
        # Serialize against in-flight send() so we don't tear down a writer mid-drain.
        async with self.protocol.lock:
            await self.protocol.close()
        log.info("Disconnected")

    async def send(self, data: bytes) -> None:
        try:
            await self.protocol.send(data)
        except Exception as e:
            raise OSError(e)

    async def recv(self) -> bytes | None:
        # Each protocol.recv() call is a fresh packet boundary: a stall while a
        # packet is half-read is a desync (fatal), a stall between packets is a
        # quiet link (tolerated). The flag lives on the protocol because the
        # framing subclass holds the actual read loop.
        if self.protocol is not None:
            self.protocol.mid_message = False

        return await self.protocol.recv()
