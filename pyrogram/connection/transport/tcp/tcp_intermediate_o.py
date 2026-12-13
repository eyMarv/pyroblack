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

import logging
import os
from struct import pack, unpack
from typing import TYPE_CHECKING

from pyrogram.crypto import aes

from .tcp import TCP

if TYPE_CHECKING:
    import asyncio

log = logging.getLogger(__name__)


class TCPIntermediateO(TCP):
    RESERVED = (b"HEAD", b"POST", b"GET ", b"OPTI", b"\xee" * 4)

    def __init__(
        self,
        ipv6: bool,
        proxy: dict,
        crypto_executor=None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        super().__init__(ipv6, proxy, crypto_executor, loop)

        self.encrypt = None
        self.decrypt = None

    async def connect(self, address: tuple) -> None:
        await super().connect(address)

        while True:
            nonce = bytearray(os.urandom(64))

            if (
                bytes([nonce[0]]) != b"\xef"
                and nonce[:4] not in self.RESERVED
                and nonce[4:8] != b"\x00" * 4
            ):
                nonce[56] = nonce[57] = nonce[58] = nonce[59] = 0xEE
                break

        temp = bytearray(nonce[55:7:-1])

        self.encrypt = (nonce[8:40], nonce[40:56], bytearray(1))
        self.decrypt = (temp[0:32], temp[32:48], bytearray(1))

        nonce[56:64] = aes.ctr256_encrypt(nonce, *self.encrypt)[56:64]

        await super().send(nonce)

    async def send(self, data: bytes, *args) -> None:
        if len(data) > self.MAX_FRAME_SIZE:
            msg = f"MTProto frame too large: {len(data)} bytes"
            raise ValueError(msg)

        async with self.lock:
            payload = await self.loop.run_in_executor(
                self.crypto_executor,
                aes.ctr256_encrypt,
                pack("<i", len(data)) + data,
                *self.encrypt,
            )
            await self._send_unlocked(payload)

    async def recv(self, length: int = 0) -> bytes | None:
        length = await super().recv(4)

        if length is None:
            return None

        length = aes.ctr256_decrypt(length, *self.decrypt)

        frame_size = unpack("<i", length)[0]
        if frame_size < 0 or frame_size > self.MAX_FRAME_SIZE:
            msg = f"invalid MTProto frame size: {frame_size} bytes"
            raise OSError(msg)

        data = await super().recv(frame_size)

        if data is None:
            return None

        return await self.loop.run_in_executor(
            self.crypto_executor,
            aes.ctr256_decrypt,
            data,
            *self.decrypt,
        )
