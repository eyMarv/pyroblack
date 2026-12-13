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
from typing import BinaryIO, Callable

import pyrogram
from pyrogram.streaming import AdaptiveBucket
from pyrogram.transfers import PACER_BURST, UploadTransfer, _env_int
from pyrogram.utils import run_sync

log = logging.getLogger(__name__)


class SaveFile:
    def _get_upload_pacer(
        self,
        dc_id: int,
        *,
        is_bot: bool,
        is_premium: bool,
    ) -> AdaptiveBucket:
        """Return the shared account/DC admission bucket for uploads."""
        if is_bot:
            rate = _env_int("PYROBLACK_UPLOAD_RATE_BOT", 32)
            ceiling = _env_int("PYROBLACK_UPLOAD_RATE_CEILING_BOT", 64)
        elif is_premium:
            rate = _env_int("PYROBLACK_UPLOAD_RATE_PREMIUM", 300)
            ceiling = _env_int("PYROBLACK_UPLOAD_RATE_CEILING_PREMIUM", 400)
        else:
            rate = _env_int("PYROBLACK_UPLOAD_RATE_USER", 32)
            ceiling = _env_int("PYROBLACK_UPLOAD_RATE_CEILING_USER", 64)

        pacer = self._upload_pacers.get(dc_id)
        if pacer is None:
            pacer = AdaptiveBucket(
                rate=rate,
                ceiling=max(rate, ceiling),
                burst=PACER_BURST,
                step=1.0,
            )
            self._upload_pacers[dc_id] = pacer
        return pacer

    async def save_file(
        self: pyrogram.Client,
        path: str | BinaryIO,
        file_id: int | None = None,
        file_part: int = 0,
        progress: Callable | None = None,
        progress_args: tuple = (),
    ):
        """Upload a file onto Telegram servers, without actually sending the message to anyone.

        Useful whenever an InputFile type is required.

        .. include:: /_includes/usable-by/users-bots.rst

        Parameters
        ----------
            path (``str`` | ``BinaryIO``):
                The path of the file you want to upload that exists on your local machine or a binary file-like object
                with its attribute ".name" set for in-memory uploads.

            file_id (``int``, *optional*):
                In case a file part expired, pass the file_id and the file_part to retry uploading that specific chunk.

            file_part (``int``, *optional*):
                In case a file part expired, pass the file_id and the file_part to retry uploading that specific chunk.

            progress (``Callable``, *optional*):
                Pass a callback function to view the file transmission progress.
                The function must take *(current, total)* as positional arguments (look at Other Parameters below for a
                detailed description) and will be called back each time a new file chunk has been successfully
                transmitted.

            progress_args (``tuple``, *optional*):
                Extra custom arguments for the progress callback function.

        Returns
        -------
            ``InputFile | InputFileBig``: On success, the uploaded file is returned.

        Raises
        ------
            RPCError: In case of a Telegram RPC error.

        """
        transfer = UploadTransfer(
            self,
            path,
            file_id=file_id,
            file_part=file_part,
            progress=progress,
            progress_args=progress_args,
        )
        return await transfer.run()

    async def preload(self, fp, part_size):
        """Pre-read up to *part_size* bytes from *fp* off the event loop.

        Restored for pyroblack <= 2.7.6 compatibility — ``Client.preload`` was a
        public method on the Advanced mixin. The rebased ``save_file`` now reads
        chunks inline, so this helper is unused by the upload path; it is kept
        purely so external callers of ``await client.preload(fp, n)`` still work.
        """
        return await run_sync(fp.read, part_size)
