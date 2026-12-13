#  Pyroblack - Telegram MTProto API Client Library for Python
#  Copyright (C) 2017-2024 Dan <https://github.com/delivrance>
#  Copyright (C) 2024-present eyMarv <https://github.com/eyMarv>
#  Maintainer: irisXDR <https://github.com/irisXDR>

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import logging
import os
import time
from typing import TYPE_CHECKING

from pyrogram.crypto import aes, faketls

from .tcp import TCP
from .tcp_abridged_o import TCPAbridgedO
from .faketls_records import (
    GREETING_RESPONSE_PREFIXES,
    RECORD_LENGTH_SIZE,
    FakeTlsRecords,
)

if TYPE_CHECKING:
    import asyncio

log = logging.getLogger(__name__)

OBFUSCATED2_SECRET_SIZE = 16
ABRIDGED_OBFUSCATE_TAG = b"\xef\xef\xef\xef"


def decode_mtproxy_secret(secret: str | bytes) -> bytes:
    """Decode a classic hex/base64 MTProxy secret without logging it.

    Plain secrets are exactly 16 bytes. Random-padding secrets carry a ``dd``
    marker and are 17 bytes. Fake-TLS secrets carry an ``ee`` marker, a 16-byte
    key, and an ASCII SNI domain.
    """
    if isinstance(secret, bytes):
        encoded = secret
    else:
        encoded = secret.strip().encode()

    try:
        decoded = bytes.fromhex(encoded.decode())
    except (ValueError, UnicodeDecodeError):
        padding = b"=" * (-len(encoded) % 4)
        try:
            decoded = base64.b64decode(encoded + padding, altchars=b"-_", validate=True)
        except (binascii.Error, ValueError) as e:
            msg = "MTProxy secret must be hex, base64url, or base64"
            raise ValueError(msg) from e

    if len(decoded) == OBFUSCATED2_SECRET_SIZE:
        return decoded
    if (
        len(decoded) == OBFUSCATED2_SECRET_SIZE + 1
        and decoded[:1] == b"\xdd"
    ):
        return decoded
    if len(decoded) > OBFUSCATED2_SECRET_SIZE + 1 and decoded[:1] == b"\xee":
        domain = decoded[OBFUSCATED2_SECRET_SIZE + 1 :]
        try:
            domain.decode("ascii")
        except UnicodeDecodeError as e:
            msg = "ee MTProxy secret carries a non-ASCII SNI domain"
            raise ValueError(msg) from e
        return decoded

    msg = (
        "MTProxy secret must decode to 16 bytes (plain), 17 with a dd marker, "
        "or an ee marker followed by a 16-byte key and domain"
    )
    raise ValueError(msg)


def mtproxy_uses_random_padding(secret: str | bytes) -> bool:
    decoded = decode_mtproxy_secret(secret)
    return len(decoded) > OBFUSCATED2_SECRET_SIZE and decoded[:1] in {b"\xdd", b"\xee"}


def mtproxy_fake_tls_domain(secret: str | bytes) -> str | None:
    decoded = decode_mtproxy_secret(secret)
    if len(decoded) > OBFUSCATED2_SECRET_SIZE + 1 and decoded[:1] == b"\xee":
        return decoded[OBFUSCATED2_SECRET_SIZE + 1 :].decode("ascii")
    return None


def mtproxy_bare_secret(secret: str | bytes) -> bytes:
    decoded = decode_mtproxy_secret(secret)
    if len(decoded) > OBFUSCATED2_SECRET_SIZE and decoded[:1] in {b"\xdd", b"\xee"}:
        return decoded[1 : OBFUSCATED2_SECRET_SIZE + 1]
    return decoded


class _FakeTlsReader:
    def __init__(self, records: FakeTlsRecords):
        self._records = records

    async def readexactly(self, length: int) -> bytes:
        data = await self._records.recv(length)
        if data is None:
            raise asyncio.IncompleteReadError(bytes(), length)
        return data


class _FakeTlsWriter:
    def __init__(self, writer, records: FakeTlsRecords):
        self._writer = writer
        self._records = records

    def write(self, data: bytes) -> None:
        self._writer.write(self._records.wrap(data))

    async def drain(self) -> None:
        await self._writer.drain()

    def close(self) -> None:
        self._writer.close()

    def is_closing(self) -> bool:
        return self._writer.is_closing()

    async def wait_closed(self) -> None:
        await self._writer.wait_closed()

    def get_extra_info(self, name: str, default=None):
        return self._writer.get_extra_info(name, default)

    def write_eof(self) -> None:
        self._writer.write_eof()


class TCPMTProxyAbridged(TCPAbridgedO):
    """Abridged MTProto framing carried by classic obfuscated2 MTProxy."""

    OBFUSCATE_TAG = ABRIDGED_OBFUSCATE_TAG
    RESERVED = TCPAbridgedO.RESERVED + (b"\xdd" * 4, b"\xee" * 4)

    def __init__(
        self,
        ipv6: bool,
        proxy: dict,
        crypto_executor=None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        super().__init__(ipv6, proxy, crypto_executor, loop)
        self.dc_id = None

    def _build_header(self) -> bytes:
        if self.dc_id is None:
            msg = "MTProxy transport requires a protocol dc_id"
            raise ValueError(msg)

        encoded_secret = self.proxy.get("secret", "")
        secret = mtproxy_bare_secret(encoded_secret)

        while True:
            nonce = bytearray(os.urandom(64))
            if (
                nonce[0] != 0xEF
                and bytes(nonce[:4]) not in self.RESERVED
                and nonce[4:8] != b"\x00" * 4
            ):
                break

        reversed_tail = bytearray(nonce[55:7:-1])
        encrypt_key = hashlib.sha256(bytes(nonce[8:40]) + secret).digest()
        encrypt_iv = bytearray(nonce[40:56])
        decrypt_key = hashlib.sha256(bytes(reversed_tail[0:32]) + secret).digest()
        decrypt_iv = bytearray(reversed_tail[32:48])

        self.encrypt = (encrypt_key, encrypt_iv, bytearray(1))
        self.decrypt = (decrypt_key, decrypt_iv, bytearray(1))

        nonce[56:60] = self.OBFUSCATE_TAG
        nonce[60:62] = self.dc_id.to_bytes(2, "little", signed=True)
        # Encrypting the complete nonce both encodes the tag/dc bytes and
        # advances the keystream by the 64-byte header exactly once.
        nonce[56:64] = aes.ctr256_encrypt(bytes(nonce), *self.encrypt)[56:64]
        return bytes(nonce)

    async def _read_raw(self, length: int) -> bytes | None:
        try:
            return await self._raw_reader.readexactly(length)
        except asyncio.IncompleteReadError:
            return None

    async def _greet_fake_tls_proxy(self, *, domain: str, secret: bytes) -> None:
        hello = faketls.build_client_hello(
            domain=domain,
            secret=secret,
            unix_time=int(time.time()),
        )
        self._raw_writer.write(hello.record)
        await self._raw_writer.drain()

        response = await self._read_greeting_response()
        if not faketls.server_hello_is_authentic(
            response,
            secret=secret,
            client_random=hello.random,
        ):
            msg = "fake-TLS: proxy answered without knowing the secret"
            raise OSError(msg)

    async def connect(self, address: tuple) -> None:
        # TCP.connect has already connected to the proxy address for the
        # mtproxy scheme. The address argument remains the Telegram DC address
        # and is intentionally not dialed directly.
        await TCP.connect(self, address)
        self._raw_reader = self.reader
        self._raw_writer = self.writer

        header = self._build_header()
        encoded_secret = self.proxy.get("secret", "")
        secret = mtproxy_bare_secret(encoded_secret)
        domain = mtproxy_fake_tls_domain(encoded_secret)

        if domain is None:
            await TCP.send(self, header)
            if self.proxy.get("scheme", "").lower() == "web":
                log.info("Using WEB relay %s", self.proxy.get("hostname"))
            else:
                log.info("Using classic MTProxy %s", self.proxy.get("hostname"))
        else:
            await self._greet_fake_tls_proxy(domain=domain, secret=secret)
            records = FakeTlsRecords(self._read_raw, prologue=header)
            self.reader = _FakeTlsReader(records)
            self.writer = _FakeTlsWriter(self._raw_writer, records)
            log.info("Using fake-TLS MTProxy %s", self.proxy.get("hostname"))
