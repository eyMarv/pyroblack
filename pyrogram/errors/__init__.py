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

# EXCEPTION_AVAIL kept for pyroblack <= 2.7.2 compatibility
from __future__ import annotations

EXCEPTION_AVAIL = False
try:
    from .exceptions import *
except ImportError:
    pass
else:
    EXCEPTION_AVAIL = True

from typing import Optional

from .pyromod.listener_stopped import ListenerStopped
from .pyromod.listener_timeout import ListenerTimeout
from .rpc_error import RPCError, UnknownError
from .transfer_errors import (
    DownloadWorkerError,
    FileReferenceRefreshError,
    FloodExhaustedError,
    InvalidFileSizeError,
    PartialDownloadError,
    StorageLockConflictError,
    TransferCancelledError,
    TransferError,
)
from .transfer_errors import (
    DownloadWorkerError,
    FileReferenceRefreshError,
    FloodExhaustedError,
    InvalidFileSizeError,
    PartialDownloadError,
    StorageLockConflictError,
    TransferCancelledError,
    TransferError,
)

# pyroblack <= 2.7.6 published ``__all__`` here (including every generated RPC
# error name). It is rebuilt below, after the exception classes are defined.
__all__ = [
    "BadMsgNotification",
    "CDNFileHashMismatch",
    "DownloadWorkerError",
    "FileReferenceRefreshError",
    "FloodExhaustedError",
    "InvalidFileSizeError",
    "PartialDownloadError",
    "StorageLockConflictError",
    "TransferCancelledError",
    "TransferError",
    "ListenerStopped",
    "ListenerTimeout",
    "RPCError",
    "SecurityCheckMismatch",
    "SecurityError",
    "UnknownError",
    "DownloadWorkerError",
    "FileReferenceRefreshError",
    "FloodExhaustedError",
    "InvalidFileSizeError",
    "PartialDownloadError",
    "StorageLockConflictError",
    "TransferCancelledError",
    "TransferError",
]


class BadMsgNotification(Exception):
    descriptions = {
        16: "The msg_id is too low, the client time has to be synchronized.",
        17: "The msg_id is too high, the client time has to be synchronized.",
        18: "Incorrect two lower order of the msg_id bits, the server expects the client message "
        "msg_id to be divisible by 4.",
        19: "The container msg_id is the same as the msg_id of a previously received message.",
        20: "The message is too old, it cannot be verified by the server.",
        32: "The msg_seqno is too low.",
        33: "The msg_seqno is too high.",
        34: "An even msg_seqno was expected, but an odd one was received.",
        35: "An odd msg_seqno was expected, but an even one was received.",
        48: "Incorrect server salt.",
        64: "Invalid container.",
    }

    def __init__(self, code) -> None:
        description = self.descriptions.get(code, "Unknown error code")
        super().__init__(f"[{code}] {description}")


class SecurityError(Exception):
    """Generic security error."""

    @classmethod
    def check(cls, cond: bool, msg: str) -> None:
        """Raises this exception if the condition is false."""
        if not cond:
            msg_0 = f"Check failed: {msg}"
            raise cls(msg_0)


class SecurityCheckMismatch(SecurityError):
    """Raised when a security check mismatch occurs."""

    def __init__(self, msg: str | None = None) -> None:
        super().__init__(
            "A security check mismatch has occurred." if msg is None else msg
        )


class CDNFileHashMismatch(SecurityError):
    """Raised when a CDN file hash mismatch occurs."""

    def __init__(self, msg: str | None = None) -> None:
        super().__init__(
            "A CDN file hash mismatch has occurred." if msg is None else msg
        )


if EXCEPTION_AVAIL:
    # The generated RPC exception modules are star-imported above but declare no
    # ``__all__`` of their own, so collect their public error classes here to
    # match the v2.7.6 behaviour of re-exporting every error name.
    __all__ += sorted(
        name
        for name, obj in list(globals().items())
        if not name.startswith("_")
        and isinstance(obj, type)
        and issubclass(obj, RPCError)
        and name not in __all__
    )

