"""Typed transfer/storage errors raised by high-level media operations.

They intentionally inherit from the broad exception families Pyroblack callers
already catch (``OSError``/``RuntimeError``) while adding precise types for
applications that need structured recovery.
"""


class TransferError(OSError):
    """Base class for media transfer failures."""


class PartialDownloadError(TransferError):
    """A download ended before the expected byte count was transferred."""


class DownloadWorkerError(TransferError):
    """A parallel download worker failed terminally."""


class FloodExhaustedError(TransferError):
    """Retry budget was exhausted while Telegram kept applying flood control."""


class TransferCancelledError(TransferError):
    """A transfer was deliberately cancelled before completion."""


class InvalidFileSizeError(TransferError):
    """Telegram or the caller supplied an inconsistent file size."""


class FileReferenceRefreshError(TransferError):
    """An expired file reference could not be refreshed from source context."""


class StorageLockConflictError(RuntimeError):
    """A session database is already locked by another live process."""
