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

import logging
import threading
import time

log = logging.getLogger(__name__)


class _MsgIdGenerator:
    """Monotonic, server-synchronized msg_id source (ported from wzgram).

    Two properties the old ``time.time()`` based generator lacked:

    * Monotonic: the counter runs off ``time.monotonic()`` against a wall-clock
      base, so NTP steps or a backwards system clock can never emit a msg_id
      lower than one already sent (which the server rejects as a replay and
      used to wedge in-flight transfers).
    * Synced: :meth:`sync` slides our clock onto the server's whenever a
      BadMsgNotification (code 16/17) reports skew — the cause of whole upload
      lanes stalling behind BadMsg retries on skewed hosts.
    """

    _lock = threading.Lock()
    _last_msg_id = 0
    _base_wall = time.time()
    _base_mono = time.monotonic()
    time_offset = 0.0

    @classmethod
    def now(cls) -> float:
        return cls._base_wall + (time.monotonic() - cls._base_mono) + cls.time_offset

    @classmethod
    def sync(cls, server_msg_id: int, rejected: bool = False) -> None:
        cls.sync_time(server_msg_id >> 32)

        if rejected:
            with cls._lock:
                cls._last_msg_id = 0

    @classmethod
    def sync_time(cls, server_time: float) -> None:
        """Synchronize the msg_id clock to an authoritative server timestamp."""
        with cls._lock:
            cls._base_wall = time.time()
            cls._base_mono = time.monotonic()
            cls.time_offset = float(server_time) - cls._base_wall

        if abs(cls.time_offset) > 30:
            log.info(
                "System clock is off, time offset set to %.1fs", cls.time_offset
            )

    def __call__(self) -> int:
        now = self.now()

        with _MsgIdGenerator._lock:
            msg_id = int(now * 2**32) & ~3

            if msg_id <= _MsgIdGenerator._last_msg_id:
                msg_id = _MsgIdGenerator._last_msg_id + 4

            _MsgIdGenerator._last_msg_id = msg_id

            return msg_id


MsgId = _MsgIdGenerator()
