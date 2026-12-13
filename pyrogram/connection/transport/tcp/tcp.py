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
import ipaddress
import logging
import os
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import TypedDict

try:
    import socks
except ImportError as e:
    e.msg = (
        "PySocks is missing and Pyrogram can't run without. "
        'Please install it using "pip3 install pysocks".'
    )
    raise

from pyrogram import utils

from .web_proxy_carrier import WebProxyCarrier

log = logging.getLogger(__name__)

# pyroblack <= 2.7.6 exported these two names, and third-party transports import
# them to describe a proxy. ``TCP`` now takes a plain ``dict`` and resolves the
# scheme with ``getattr(socks, scheme.upper())``, but the mapping and the
# TypedDict remain the documented shape of the ``proxy`` argument.
proxy_type_by_scheme: dict[str, int] = {
    "SOCKS4": socks.SOCKS4,
    "SOCKS5": socks.SOCKS5,
    "HTTP": socks.HTTP,
}


class Proxy(TypedDict):
    scheme: str
    hostname: str
    port: int
    username: str | None
    password: str | None


class TCP:
    TIMEOUT = 10
    CONNECT_TIMEOUT = int(os.environ.get("PYROBLACK_CONNECT_TIMEOUT", 10))
    # Maximum plaintext bytes carried by one MTProto transport frame. The
    # abridged long form can encode at most 0xFFFFFF 4-byte words; use the
    # same ceiling for every transport so malformed intermediate/full frames
    # cannot make recv() allocate unbounded memory.
    MAX_FRAME_SIZE = 0xFFFFFF * 4

    def __init__(
        self,
        ipv6: bool,
        proxy: dict,
        crypto_executor: ThreadPoolExecutor | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self.socket = None

        self.is_connected = False
        # True while a packet was read only partway: an idle timeout there means
        # stream desync (fatal), while an idle timeout at a packet boundary is
        # just a quiet link (tolerated, the receive loop keeps reading).
        self.mid_message = False

        self.reader = None  # type: Optional[asyncio.StreamReader]
        self.writer = None  # type: Optional[asyncio.StreamWriter]

        self.lock = asyncio.Lock()
        self.loop = loop or utils.get_event_loop()
        self.proxy = proxy

        self.web_carrier = None

        if crypto_executor is not None:
            self.crypto_executor = crypto_executor
            self._owns_crypto_executor = False
        else:
            self.crypto_executor = ThreadPoolExecutor(
                max_workers=1,
                thread_name_prefix="CryptoWorker",
            )
            self._owns_crypto_executor = True

        if proxy:
            hostname = proxy.get("hostname")
            scheme = proxy.get("scheme", "").lower()

            if scheme in {"mtproxy", "web"}:
                # MTProxy is not a SOCKS/HTTP relay: the proxy itself is the TCP
                # endpoint and the MTProto obfuscated2 stream is spoken through it.
                self.socket = socket.socket(
                    socket.AF_INET6 if ipv6 else socket.AF_INET,
                )
                self.socket.setblocking(False)
            else:
                try:
                    ip_address = ipaddress.ip_address(hostname)
                except ValueError:
                    self.socket = socks.socksocket(socket.AF_INET)
                else:
                    if isinstance(ip_address, ipaddress.IPv6Address):
                        self.socket = socks.socksocket(socket.AF_INET6)
                    else:
                        self.socket = socks.socksocket(socket.AF_INET)

                self.socket.set_proxy(
                    proxy_type=getattr(socks, proxy.get("scheme").upper()),
                    addr=hostname,
                    port=proxy.get("port"),
                    username=proxy.get("username"),
                    password=proxy.get("password"),
                )

                # PySocks still needs a blocking connect; keep the timeout for that path.
                self.socket.settimeout(TCP.TIMEOUT)
            log.info("Using proxy %s", hostname)
        else:
            # Native non-blocking socket so we can use asyncio sock_connect
            # (no temporary ThreadPoolExecutor per connect).
            self.socket = socket.socket(
                socket.AF_INET6 if ipv6 else socket.AF_INET,
            )
            self.socket.setblocking(False)

    @staticmethod
    def _canonical_web_hostname(hostname: str) -> str:
        hostname = hostname.strip().rstrip(".")
        if not hostname:
            msg = "WEB proxy hostname is empty"
            raise ValueError(msg)
        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            pass
        else:
            msg = "WEB proxy hostname must not be an IP literal"
            raise ValueError(msg)
        try:
            canonical = hostname.encode("idna").decode("ascii").lower()
        except UnicodeError as e:
            msg = "WEB proxy hostname is not a valid DNS name"
            raise ValueError(msg) from e
        if "." not in canonical:
            msg = "WEB proxy hostname must not be a single-label name"
            raise ValueError(msg)
        return canonical

    async def connect(self, address: tuple) -> None:
        proxy_scheme = self.proxy.get("scheme", "").lower() if self.proxy else ""
        using_mtproxy = proxy_scheme == "mtproxy"
        using_web_proxy = proxy_scheme == "web"

        if using_web_proxy:
            # Imported lazily: the MTProxy transport module itself subclasses TCP.
            from .tcp_mtproxy_abridged import (
                decode_mtproxy_secret,
                mtproxy_fake_tls_domain,
            )

            encoded_secret = self.proxy.get("secret", "")
            if mtproxy_fake_tls_domain(encoded_secret) is not None:
                msg = "WEB relay cannot carry ee fake-TLS secrets"
                raise ValueError(msg)

            hostname = self._canonical_web_hostname(self.proxy.get("hostname", ""))
            carrier = WebProxyCarrier(
                hostname,
                secret=decode_mtproxy_secret(encoded_secret),
            )
            # The carrier's HTTP requests, long poll and welcome handshake each
            # carry their own protocol timeouts; wrapping the sum in the short
            # TCP connect timeout would cut a valid relay handshake short.
            await carrier.start()
            self.web_carrier = carrier
            self.is_connected = True
            return

        if using_mtproxy:
            # Let asyncio/getaddrinfo choose the proxy address family. The
            # ``ipv6`` setting describes Telegram DC preference, not the
            # network family of an unrelated proxy hostname.
            try:
                self.reader, self.writer = await asyncio.wait_for(
                    asyncio.open_connection(
                        self.proxy.get("hostname"),
                        int(self.proxy.get("port")),
                    ),
                    TCP.CONNECT_TIMEOUT,
                )
            except asyncio.TimeoutError:
                msg = "Connection timed out"
                raise TimeoutError(msg)
        elif self.proxy:
            # PySocks connect is blocking — raise the socket timeout to match
            # CONNECT_TIMEOUT, then offload to a throwaway executor.
            self.socket.settimeout(TCP.CONNECT_TIMEOUT)
            with ThreadPoolExecutor(1) as executor:
                await self.loop.run_in_executor(executor, self.socket.connect, address)
        else:
            try:
                await asyncio.wait_for(
                    self.loop.sock_connect(self.socket, address),
                    TCP.CONNECT_TIMEOUT,
                )
            except asyncio.TimeoutError:
                msg = "Connection timed out"
                raise TimeoutError(msg)

        if not using_mtproxy:
            self.reader, self.writer = await asyncio.open_connection(sock=self.socket)

        self.is_connected = True

        # Socket tuning (wzgram-compatible throughput stack):
        # - TCP_NODELAY: send full MTProto parts immediately (no Nagle delay)
        # - SO_KEEPALIVE: detect dead media sessions
        # - 4 MiB SO_SNDBUF/SO_RCVBUF: raise the floor far above default
        #   (~tens of KB). Kernel may double this for bookkeeping (~8 MiB).
        #   This matches wzgram/pyrofork and keeps multi-part media sessions
        #   fed; BDP for typical VPS→DC paths is usually within this window.
        try:
            sock = self.writer.get_extra_info("socket")
            if sock is not None:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * 1024 * 1024)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        except OSError:
            pass

    async def close(self) -> None:
        self.is_connected = False

        if self.web_carrier is not None:
            carrier, self.web_carrier = self.web_carrier, None
            try:
                await carrier.close()
            except Exception as e:
                log.info("WEB proxy close exception: %s %s", type(e).__name__, e)

        try:
            if self.writer is not None:
                self.writer.close()
                await asyncio.wait_for(self.writer.wait_closed(), TCP.TIMEOUT)
        except Exception as e:
            log.info("Close exception: %s %s", type(e).__name__, e)
        finally:
            if self._owns_crypto_executor and self.crypto_executor is not None:
                self.crypto_executor.shutdown(wait=False)
                self.crypto_executor = None

    async def _send_unlocked(self, data: bytes) -> None:
        """Write one frame; callers must already hold ``self.lock``.

        Obfuscated stream transports serialize CTR encryption and the socket
        write under the same lock. Keeping the raw write separate prevents a
        subclass from deadlocking on the non-reentrant asyncio lock.
        """
        if self.web_carrier is not None:
            try:
                await self.web_carrier.send(data)
            except Exception as e:
                log.info("Send exception: %s %s", type(e).__name__, e)
                raise OSError(e)
            return

        if not self.is_connected or self.writer is None:
            raise OSError("Connection closed")

        try:
            self.writer.write(data)
            await self.writer.drain()
        except Exception as e:
            log.info("Send exception: %s %s", type(e).__name__, e)
            raise OSError(e)

    async def send(self, data: bytes) -> None:
        async with self.lock:
            await self._send_unlocked(data)

    async def recv(self, length: int = 0):
        if length <= 0:
            return b""

        if self.web_carrier is not None:
            return await self.web_carrier.recv(length)

        chunks = []
        received = 0

        while received < length:
            try:
                chunk = await asyncio.wait_for(
                    self.reader.read(length - received),
                    TCP.TIMEOUT,
                )
            except asyncio.TimeoutError:
                if received or self.mid_message:
                    raise OSError("Connection desynchronised mid-message")

                raise TimeoutError("Socket read timed out")
            except OSError:
                return None

            if not chunk:
                return None

            chunks.append(chunk)
            received += len(chunk)
            self.mid_message = True

        return chunks[0] if len(chunks) == 1 else b"".join(chunks)
