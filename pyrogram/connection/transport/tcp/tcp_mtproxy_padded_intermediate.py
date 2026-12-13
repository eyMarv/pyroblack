#  Pyroblack - Telegram MTProto API Client Library for Python

from __future__ import annotations

import os
import random
from struct import pack, unpack

from pyrogram.crypto import aes

from .tcp import TCP
from .tcp_mtproxy_abridged import TCPMTProxyAbridged

PADDED_INTERMEDIATE_OBFUSCATE_TAG = b"\xdd\xdd\xdd\xdd"


def strip_padding(payload: bytes) -> bytes:
    """Remove random padding using the MTProto packet shape heuristics."""
    if len(payload) < 24:
        return payload[:4]

    if len(payload) >= 20 and int.from_bytes(payload[:8], "little") == 0:
        return payload[: 20 + int.from_bytes(payload[16:20], "little")]

    return payload[: len(payload) - (len(payload) - 8) % 16]


class TCPMTProxyPaddedIntermediate(TCPMTProxyAbridged):
    """Random-padded intermediate framing for dd-prefixed MTProxy secrets."""

    OBFUSCATE_TAG = PADDED_INTERMEDIATE_OBFUSCATE_TAG

    async def send(self, data: bytes, *args) -> None:
        if len(data) > self.MAX_FRAME_SIZE:
            msg = f"MTProto frame too large: {len(data)} bytes"
            raise ValueError(msg)

        padding = os.urandom(random.randint(0, 15))
        frame = pack("<i", len(data) + len(padding)) + data + padding

        async with self.lock:
            payload = await self.loop.run_in_executor(
                self.crypto_executor,
                aes.ctr256_encrypt,
                frame,
                *self.encrypt,
            )
            await self._send_unlocked(payload)

    async def recv(self, length: int = 0) -> bytes | None:
        length = await TCP.recv(self, 4)
        if length is None:
            return None

        length = aes.ctr256_decrypt(length, *self.decrypt)
        frame_size = unpack("<i", length)[0]
        if frame_size < 0 or frame_size > self.MAX_FRAME_SIZE:
            msg = f"invalid MTProto frame size: {frame_size} bytes"
            raise OSError(msg)

        payload = await TCP.recv(self, frame_size)
        if payload is None:
            return None

        payload = await self.loop.run_in_executor(
            self.crypto_executor,
            aes.ctr256_decrypt,
            payload,
            *self.decrypt,
        )
        return strip_padding(payload)
