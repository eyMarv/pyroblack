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

import asyncio
import logging
import time
from hashlib import sha1
from io import BytesIO
from os import urandom

import pyrogram
from pyrogram import raw
from pyrogram.connection import Connection
from pyrogram.crypto import aes, prime, rsa
from pyrogram.errors import SecurityCheckMismatch
from pyrogram.raw.core import Int, Long, TLObject

from .internals import MsgId

log = logging.getLogger(__name__)


class Auth:
    MAX_RETRIES = 5

    def __init__(
        self,
        client: "pyrogram.Client",
        dc_id: int,
        test_mode: bool,
    ) -> None:
        self.dc_id = dc_id
        self.test_mode = test_mode
        self.ipv6 = client.ipv6
        self.proxy = client.proxy
        # Use the client's transport mode so the auth handshake matches the
        # session (1 = TCPAbridged non-obfuscated by default).
        self.mode = getattr(client, "connection_mode", 1)

        self.connection = None

    @staticmethod
    def pack(data: TLObject) -> bytes:
        return bytes(8) + Long(MsgId()) + Int(len(data.write())) + data.write()

    @staticmethod
    def unpack(b: BytesIO):
        b.seek(20)  # Skip auth_key_id (8), message_id (8) and message_length (4)
        return TLObject.read(b)

    async def invoke(self, data: TLObject):
        data = self.pack(data)
        await self.connection.send(data)
        response = BytesIO(await self.connection.recv())

        return self.unpack(response)

    async def create(self):
        """https://core.telegram.org/mtproto/auth_key
        https://core.telegram.org/mtproto/samples-auth_key.
        """
        retries_left = self.MAX_RETRIES

        # The server may close the connection at any time, causing the auth key creation to fail.
        # If that happens, just try again up to MAX_RETRIES times.
        while True:
            self.connection = Connection(
                self.dc_id,
                self.test_mode,
                self.ipv6,
                self.proxy,
                mode=self.mode,
            )

            try:
                log.info(f"Start creating a new auth key on DC{self.dc_id}")

                await self.connection.connect()

                # Step 1; Step 2
                nonce = int.from_bytes(urandom(16), "little", signed=True)
                log.debug(f"Send req_pq: {nonce}")
                res_pq = await self.invoke(raw.functions.ReqPqMulti(nonce=nonce))
                log.debug(f"Got ResPq: {res_pq.server_nonce}")
                log.debug(
                    f"Server public key fingerprints: {res_pq.server_public_key_fingerprints}"
                )
                SecurityCheckMismatch.check(
                    nonce == res_pq.nonce, "nonce == res_pq.nonce"
                )

                for i in res_pq.server_public_key_fingerprints:
                    if i in rsa.server_public_keys:
                        log.debug(f"Using fingerprint: {i}")
                        public_key_fingerprint = i
                        break
                    log.debug(f"Fingerprint unknown: {i}")
                else:
                    msg = "Public key not found"
                    raise Exception(msg)

                # Step 3
                pq = int.from_bytes(res_pq.pq, "big")
                log.debug(f"Start PQ factorization: {pq}")
                start = time.time()
                g = prime.decompose(pq)
                p, q = sorted((g, pq // g))  # p < q
                log.debug(
                    f"Done PQ factorization ({round(time.time() - start, 3)}s): {p} {q}"
                )

                # Step 4
                server_nonce = res_pq.server_nonce
                new_nonce = int.from_bytes(urandom(32), "little", signed=True)

                data = raw.types.PQInnerData(
                    pq=res_pq.pq,
                    p=p.to_bytes(4, "big"),
                    q=q.to_bytes(4, "big"),
                    nonce=nonce,
                    server_nonce=server_nonce,
                    new_nonce=new_nonce,
                ).write()

                sha = sha1(data).digest()
                padding = urandom(-(len(data) + len(sha)) % 255)
                data_with_hash = sha + data + padding
                encrypted_data = rsa.encrypt(data_with_hash, public_key_fingerprint)

                log.debug("Done encrypt data with RSA")

                # Step 5. TODO: Handle "server_DH_params_fail". Code assumes response is ok
                log.debug("Send req_DH_params")
                server_dh_params = await self.invoke(
                    raw.functions.ReqDHParams(
                        nonce=nonce,
                        server_nonce=server_nonce,
                        p=p.to_bytes(4, "big"),
                        q=q.to_bytes(4, "big"),
                        public_key_fingerprint=public_key_fingerprint,
                        encrypted_data=encrypted_data,
                    ),
                )

                if isinstance(server_dh_params, raw.types.ServerDHParamsFail):
                    msg = "Server rejected DH parameters"
                    raise SecurityCheckMismatch(msg)
                SecurityCheckMismatch.check(
                    isinstance(server_dh_params, raw.types.ServerDHParamsOk),
                    "server_dh_params is server_DH_params_ok",
                )
                SecurityCheckMismatch.check(
                    nonce == server_dh_params.nonce,
                    "nonce == server_dh_params.nonce",
                )
                SecurityCheckMismatch.check(
                    server_nonce == server_dh_params.server_nonce,
                    "server_nonce == server_dh_params.server_nonce",
                )

                encrypted_answer = server_dh_params.encrypted_answer

                server_nonce = server_nonce.to_bytes(16, "little", signed=True)
                new_nonce = new_nonce.to_bytes(32, "little", signed=True)

                tmp_aes_key = (
                    sha1(new_nonce + server_nonce).digest()
                    + sha1(server_nonce + new_nonce).digest()[:12]
                )

                tmp_aes_iv = (
                    sha1(server_nonce + new_nonce).digest()[12:]
                    + sha1(new_nonce + new_nonce).digest()
                    + new_nonce[:4]
                )

                server_nonce = int.from_bytes(server_nonce, "little", signed=True)

                answer_with_hash = aes.ige256_decrypt(
                    encrypted_answer, tmp_aes_key, tmp_aes_iv
                )
                answer = answer_with_hash[20:]

                server_dh_inner_data = TLObject.read(BytesIO(answer))

                # Authenticate the decrypted DH payload before deriving or
                # accepting any key material from it.
                SecurityCheckMismatch.check(
                    isinstance(server_dh_inner_data, raw.types.ServerDHInnerData),
                    "decrypted answer is server_DH_inner_data",
                )
                SecurityCheckMismatch.check(
                    nonce == server_dh_inner_data.nonce,
                    "nonce == server_dh_inner_data.nonce",
                )
                SecurityCheckMismatch.check(
                    server_nonce == server_dh_inner_data.server_nonce,
                    "server_nonce == server_dh_inner_data.server_nonce",
                )
                SecurityCheckMismatch.check(
                    answer_with_hash[:20] == sha1(server_dh_inner_data.write()).digest(),
                    "answer_with_hash[:20] == sha1(server_dh_inner_data.write()).digest()",
                )

                dh_prime = int.from_bytes(server_dh_inner_data.dh_prime, "big")
                g = server_dh_inner_data.g
                g_a = int.from_bytes(server_dh_inner_data.g_a, "big")
                SecurityCheckMismatch.check(
                    dh_prime == prime.CURRENT_DH_PRIME,
                    "dh_prime == prime.CURRENT_DH_PRIME",
                )
                SecurityCheckMismatch.check(
                    1 < g < dh_prime - 1, "1 < g < dh_prime - 1"
                )
                SecurityCheckMismatch.check(
                    1 < g_a < dh_prime - 1, "1 < g_a < dh_prime - 1"
                )
                SecurityCheckMismatch.check(
                    2 ** (2048 - 64) < g_a < dh_prime - 2 ** (2048 - 64),
                    "2 ** (2048 - 64) < g_a < dh_prime - 2 ** (2048 - 64)",
                )

                log.debug("Done decrypting and validating answer")

                delta_time = server_dh_inner_data.server_time - time.time()
                MsgId.sync_time(server_dh_inner_data.server_time)

                log.debug(f"Delta time: {round(delta_time, 3)}")

                # Step 6
                b = int.from_bytes(urandom(256), "big")
                g_b_int = pow(g, b, dh_prime)
                SecurityCheckMismatch.check(
                    1 < g_b_int < dh_prime - 1, "1 < g_b < dh_prime - 1"
                )
                SecurityCheckMismatch.check(
                    2 ** (2048 - 64) < g_b_int < dh_prime - 2 ** (2048 - 64),
                    "2 ** (2048 - 64) < g_b < dh_prime - 2 ** (2048 - 64)",
                )
                g_b = g_b_int.to_bytes(256, "big")

                retry_id = 0

                data = raw.types.ClientDHInnerData(
                    nonce=nonce,
                    server_nonce=server_nonce,
                    retry_id=retry_id,
                    g_b=g_b,
                ).write()

                sha = sha1(data).digest()
                padding = urandom(-(len(data) + len(sha)) % 16)
                data_with_hash = sha + data + padding
                encrypted_data = aes.ige256_encrypt(
                    data_with_hash, tmp_aes_key, tmp_aes_iv
                )

                log.debug("Send set_client_DH_params")
                set_client_dh_params_answer = await self.invoke(
                    raw.functions.SetClientDHParams(
                        nonce=nonce,
                        server_nonce=server_nonce,
                        encrypted_data=encrypted_data,
                    ),
                )

                # Step 7; Step 8. g_a was already range-checked before use.
                auth_key = pow(g_a, b, dh_prime).to_bytes(256, "big")
                self._check_dh_answer(
                    set_client_dh_params_answer,
                    new_nonce,
                    auth_key,
                    nonce=nonce,
                    server_nonce=server_nonce,
                )
                server_nonce = server_nonce.to_bytes(16, "little", signed=True)

                # TODO: Handle errors

                #######################
                # Security checks
                #######################

                SecurityCheckMismatch.check(
                    dh_prime == prime.CURRENT_DH_PRIME,
                    "dh_prime == prime.CURRENT_DH_PRIME",
                )
                log.debug("DH parameters check: OK")

                # https://core.telegram.org/mtproto/security_guidelines#g-a-and-g-b-validation
                g_b = int.from_bytes(g_b, "big")
                SecurityCheckMismatch.check(
                    1 < g < dh_prime - 1, "1 < g < dh_prime - 1"
                )
                SecurityCheckMismatch.check(
                    1 < g_a < dh_prime - 1, "1 < g_a < dh_prime - 1"
                )
                SecurityCheckMismatch.check(
                    1 < g_b < dh_prime - 1, "1 < g_b < dh_prime - 1"
                )
                SecurityCheckMismatch.check(
                    2 ** (2048 - 64) < g_a < dh_prime - 2 ** (2048 - 64),
                    "2 ** (2048 - 64) < g_a < dh_prime - 2 ** (2048 - 64)",
                )
                SecurityCheckMismatch.check(
                    2 ** (2048 - 64) < g_b < dh_prime - 2 ** (2048 - 64),
                    "2 ** (2048 - 64) < g_b < dh_prime - 2 ** (2048 - 64)",
                )
                log.debug("g_a and g_b validation: OK")

                # https://core.telegram.org/mtproto/security_guidelines#checking-sha1-hash-values
                answer = server_dh_inner_data.write()  # Call .write() to remove padding
                SecurityCheckMismatch.check(
                    answer_with_hash[:20] == sha1(answer).digest(),
                    "answer_with_hash[:20] == sha1(answer).digest()",
                )
                log.debug("SHA1 hash values check: OK")

                # https://core.telegram.org/mtproto/security_guidelines#checking-nonce-server-nonce-and-new-nonce-fields
                # 1st message
                SecurityCheckMismatch.check(
                    nonce == res_pq.nonce, "nonce == res_pq.nonce"
                )
                # 2nd message
                server_nonce = int.from_bytes(server_nonce, "little", signed=True)
                SecurityCheckMismatch.check(
                    nonce == server_dh_params.nonce, "nonce == server_dh_params.nonce"
                )
                SecurityCheckMismatch.check(
                    server_nonce == server_dh_params.server_nonce,
                    "server_nonce == server_dh_params.server_nonce",
                )
                # 3rd message
                SecurityCheckMismatch.check(
                    nonce == set_client_dh_params_answer.nonce,
                    "nonce == set_client_dh_params_answer.nonce",
                )
                SecurityCheckMismatch.check(
                    server_nonce == set_client_dh_params_answer.server_nonce,
                    "server_nonce == set_client_dh_params_answer.server_nonce",
                )
                server_nonce = server_nonce.to_bytes(16, "little", signed=True)
                log.debug("Nonce fields check: OK")

                # Step 9
                server_salt = aes.xor(new_nonce[:8], server_nonce[:8])

                log.debug(f"Server salt: {int.from_bytes(server_salt, 'little')}")

                log.info(
                    f"Done auth key exchange: {set_client_dh_params_answer.__class__.__name__}"
                )
            except SecurityCheckMismatch:
                # A tampered or inconsistent handshake must fail closed. Retrying
                # until a later attempt happens to pass would hide the attack or
                # implementation error that caused the mismatch.
                raise
            except Exception as e:
                log.info("Retrying due to %s: %s", type(e).__name__, e)

                if retries_left:
                    retries_left -= 1
                else:
                    raise

                await asyncio.sleep(1)
                continue
            else:
                return auth_key
            finally:
                await self.connection.close()

    @staticmethod
    def _check_dh_answer(
        answer,
        new_nonce: bytes,
        auth_key: bytes,
        *,
        nonce: int | None = None,
        server_nonce: int | None = None,
    ) -> None:
        """Require a dh_gen_ok bound to the exact generated auth key."""
        if isinstance(answer, raw.types.DhGenRetry):
            msg = "DH generation requires retry (new_nonce_hash2 mismatch)"
            raise SecurityCheckMismatch(msg)
        if isinstance(answer, raw.types.DhGenFail):
            msg = "DH generation failed (new_nonce_hash3 mismatch)"
            raise SecurityCheckMismatch(msg)
        SecurityCheckMismatch.check(
            isinstance(answer, raw.types.DhGenOk),
            "set_client_DH_params returned dh_gen_ok",
        )
        if nonce is not None:
            SecurityCheckMismatch.check(
                answer.nonce == nonce, "dh_gen_ok nonce matches request"
            )
        if server_nonce is not None:
            SecurityCheckMismatch.check(
                answer.server_nonce == server_nonce,
                "dh_gen_ok server_nonce matches request",
            )

        auth_key_aux_hash = sha1(auth_key).digest()[:8]
        expected_hash = int.from_bytes(
            sha1(new_nonce + b"\x01" + auth_key_aux_hash).digest()[4:20],
            "little",
            signed=True,
        )
        SecurityCheckMismatch.check(
            answer.new_nonce_hash1 == expected_hash,
            "new_nonce_hash1 matches the generated auth key",
        )
