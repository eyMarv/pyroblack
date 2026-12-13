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

import os
import re
from datetime import datetime
from typing import TYPE_CHECKING, Callable

import pyrogram
from pyrogram import types, utils
from pyrogram.file_id import PHOTO_TYPES, FileId, FileType

if TYPE_CHECKING:
    import io

DEFAULT_DOWNLOAD_DIR = "downloads/"


class DownloadMedia:
    async def download_media(
        self: pyrogram.Client,
        message: types.Message
        | types.Audio
        | types.Document
        | types.Photo
        | types.Sticker
        | types.Video
        | types.Animation
        | types.Voice
        | types.VideoNote
        | types.Story
        | types.PaidMediaInfo
        | types.PaidMediaPhoto
        | types.PaidMediaVideo
        | types.Thumbnail
        | types.StrippedThumbnail
        | types.PaidMediaPreview
        | str,
        file_name: str = DEFAULT_DOWNLOAD_DIR,
        in_memory: bool = False,
        block: bool = True,
        idx: int | None = None,
        progress: Callable | None = None,
        progress_args: tuple = (),
    ) -> str | io.BytesIO | list[str] | list[io.BytesIO] | None:
        """Download the media from a message.

        .. include:: /_includes/usable-by/users-bots.rst

        Parameters
        ----------
            message (:obj:`~pyrogram.types.Message` | :obj:`~pyrogram.types.Audio` | :obj:`~pyrogram.types.Document` | :obj:`~pyrogram.types.Photo` | :obj:`~pyrogram.types.Sticker` | :obj:`~pyrogram.types.Video` | :obj:`~pyrogram.types.Animation` | :obj:`~pyrogram.types.Voice` | :obj:`~pyrogram.types.VideoNote` | :obj:`~pyrogram.types.Story` | :obj:`~pyrogram.types.PaidMediaInfo` | :obj:`~pyrogram.types.PaidMediaPhoto` | :obj:`~pyrogram.types.PaidMediaVideo` | :obj:`~pyrogram.types.Thumbnail` | :obj:`~pyrogram.types.StrippedThumbnail` | :obj:`~pyrogram.types.PaidMediaPreview` | :obj:`~pyrogram.types.Story` | ``str``):
                Pass a Message containing the media, the media itself (message.audio, message.video, ...) or a file id
                as string.

            file_name (``str``, *optional*):
                A custom *file_name* to be used instead of the one provided by Telegram.
                By default, all files are downloaded in the *downloads* folder in your working directory.
                You can also specify a path for downloading files in a custom location: paths that end with "/"
                are considered directories. All non-existent folders will be created automatically.

            in_memory (``bool``, *optional*):
                Pass True to download the media in-memory.
                A binary file-like object with its attribute ".name" set will be returned.
                Defaults to False.

            block (``bool``, *optional*):
                Blocks the code execution until the file has been downloaded.
                Defaults to True.

            idx (``int``, *optional*):
                In case of a :obj:`~pyrogram.types.PaidMediaInfo` with more than one ``paid_media``, the zero based index of the :obj:`~pyrogram.types.PaidMedia` to download. Raises ``IndexError`` if the index specified does not exist in the original ``message``.

            progress (``Callable``, *optional*):
                Pass a callback function to view the file transmission progress.
                The function must take *(current, total)* as positional arguments (look at Other Parameters below for a
                detailed description) and will be called back each time a new file chunk has been successfully
                transmitted.

            progress_args (``tuple``, *optional*):
                Extra custom arguments for the progress callback function.
                You can pass anything you need to be available in the progress callback scope; for example, a Message
                object or a Client instance in order to edit the message with the updated progress status.

        Other Parameters
        ----------------
            current (``int``):
                The amount of bytes transmitted so far.

            total (``int``):
                The total size of the file.

            *args (``tuple``, *optional*):
                Extra custom arguments as defined in the ``progress_args`` parameter.
                You can either keep ``*args`` or add every single extra argument in your function signature.

        Returns
        -------
            ``str`` | ``None`` | :obj:`io.BytesIO`: On success, the absolute path of the downloaded file is returned,
            otherwise, in case the download failed or was deliberately stopped with
            :meth:`~pyrogram.Client.stop_transmission`, None is returned.
            Otherwise, in case ``in_memory=True``, a binary file-like object with its attribute ".name" set is returned.
            If the message is a :obj:`~pyrogram.types.PaidMediaInfo` with more than one ``paid_media`` containing ``minithumbnail`` and ``idx`` is not specified, then a list of paths or binary file-like objects is returned.

        Raises
        ------
            IndexError: In case of wrong value of ``idx``.
            ValueError: If the message doesn't contain any downloadable media.
            :obj:`~pyrogram.errors.RPCError`: In case of a Telegram RPC error.

        Example:
            Download media to file

            .. code-block:: python

                # Download from Message
                await app.download_media(message)

                # Download from file id
                await app.download_media(message.photo.file_id)

                # Keep track of the progress while downloading
                async def progress(current, total):
                    print(f"{current * 100 / total:.1f}%")

                await app.download_media(message, progress=progress)

            Download media in-memory

            .. code-block:: python

                file = await app.download_media(message, in_memory=True)

                file_name = file.name
                file_bytes = bytes(file.getbuffer())

        """
        medium = [message]

        if isinstance(message, types.Message):
            if message.new_chat_photo:
                medium = [message.new_chat_photo]

            elif (
                not (self.me and self.me.is_bot) and message.story
            ) or message.reply_to_story:
                story_media = message.story or message.reply_to_story or None
                if story_media and story_media.media:
                    medium = [getattr(story_media, story_media.media.value, None)]
                else:
                    medium = []

            elif message.paid_media:
                if any(
                    isinstance(paid_media, (types.PaidMediaPhoto, types.PaidMediaVideo))
                    for paid_media in message.paid_media.paid_media
                ):
                    medium = [
                        getattr(
                            paid_media, "photo", (getattr(paid_media, "video", None))
                        )
                        for paid_media in message.paid_media.paid_media
                    ]
                elif any(
                    isinstance(paid_media, types.PaidMediaPreview)
                    for paid_media in message.paid_media.paid_media
                ):
                    medium = [
                        getattr(paid_media.minithumbnail, "data", None)
                        for paid_media in message.paid_media.paid_media
                    ]
                else:
                    medium = []

            elif message.media:
                if message.photo:
                    medium = [
                        getattr(message, message.media.value, None).sizes[-1],
                    ]
                else:
                    medium = [getattr(message, message.media.value, None)]
            else:
                medium = []

        elif isinstance(message, types.Story):
            if self.me and self.me.is_bot:
                msg = "This method cannot be used by bots"
                raise ValueError(msg)
            if message.media:
                medium = [getattr(message, message.media.value, None)]
            else:
                medium = []

        elif isinstance(message, types.PaidMediaInfo):
            if any(
                isinstance(paid_media, (types.PaidMediaPhoto, types.PaidMediaVideo))
                for paid_media in message.paid_media
            ):
                medium = [
                    getattr(paid_media, "photo", (getattr(paid_media, "video", None)))
                    for paid_media in message.paid_media
                ]
            elif any(
                isinstance(paid_media, types.PaidMediaPreview)
                for paid_media in message.paid_media
            ):
                medium = [
                    getattr(paid_media.minithumbnail, "data", None)
                    for paid_media in message.paid_media
                ]
            else:
                medium = []

        elif isinstance(message, types.PaidMediaPhoto):
            medium = [message.photo]

        elif isinstance(message, types.PaidMediaVideo):
            medium = [message.video]

        elif isinstance(message, types.PaidMediaPreview):
            medium = [getattr(message.minithumbnail, "data", None)]

        elif isinstance(message, types.StrippedThumbnail):
            medium = [message.data]

        elif isinstance(message, (types.Thumbnail, str)):
            medium = [message]

        medium = types.List(filter(lambda x: x is not None, medium))

        if len(medium) == 0:
            msg = f"The message {message if isinstance(message, str) else message.id} doesn't contain any downloadable media"
            raise ValueError(
                msg,
            )

        if idx is not None:
            medium = [medium[idx]]

        dledmedia = []

        for media in medium:
            if isinstance(media, bytes):
                thumb = utils.from_inline_bytes(
                    utils.expand_inline_bytes(
                        media,
                    ),
                )
                if in_memory:
                    dledmedia.append(thumb)
                    continue

                directory, file_name = os.path.split(file_name)
                file_name = file_name or thumb.name

                if not os.path.isabs(file_name):
                    directory = self.PARENT_DIR / (directory or DEFAULT_DOWNLOAD_DIR)

                os.makedirs(directory, exist_ok=True) if not in_memory else None
                mcfn = re.sub("\\\\", "/", os.path.join(directory, file_name))
                temp_file_path = os.path.abspath(mcfn)

                with open(temp_file_path, "wb") as file:
                    file.write(thumb.getbuffer())

                dledmedia.append(temp_file_path)
                continue

            file_id_str = media if isinstance(media, str) else media.file_id

            file_id_obj = FileId.decode(file_id_str)

            if isinstance(message, types.Message) and getattr(message, "chat", None):
                source_message = message

                async def _refresh_file_reference() -> bool:
                    try:
                        fresh = await self.get_messages(
                            chat_id=source_message.chat.id,
                            message_ids=source_message.id,
                            replies=0,
                        )
                    except Exception:
                        return False

                    candidates = []
                    if getattr(fresh, "photo", None) and fresh.photo.sizes:
                        candidates.append(fresh.photo.sizes[-1])
                    if getattr(fresh, "media", None):
                        candidates.append(getattr(fresh, fresh.media.value, None))
                    if getattr(fresh, "paid_media", None):
                        for paid_media in getattr(
                            fresh.paid_media, "paid_media", []
                        ):
                            candidates.append(getattr(paid_media, "photo", None))
                            candidates.append(getattr(paid_media, "video", None))

                    for candidate in candidates:
                        fresh_file_id = getattr(candidate, "file_id", None)
                        if not fresh_file_id:
                            continue
                        try:
                            decoded = FileId.decode(fresh_file_id)
                        except Exception:
                            continue
                        if (
                            decoded.media_id == file_id_obj.media_id
                            and decoded.access_hash == file_id_obj.access_hash
                        ):
                            file_id_obj.file_reference = decoded.file_reference
                            return bool(decoded.file_reference)
                    return False

                self._register_file_reference_refresher(
                    file_id_obj, _refresh_file_reference
                )

            file_type = file_id_obj.file_type
            media_file_name = getattr(media, "file_name", "")  # TODO
            file_size = getattr(media, "file_size", 0)
            mime_type = getattr(media, "mime_type", "")
            date = getattr(media, "date", None)

            # CWE-22: Path Traversal: sanitize file name
            if media_file_name:
                # Remove any path components, keeping only the basename
                media_file_name = os.path.basename(media_file_name)
                # Remove null bytes which could cause issues
                media_file_name = media_file_name.replace("\x00", "")
                # Handle edge cases
                if not media_file_name or media_file_name in (".", ".."):
                    media_file_name = ""

            directory, file_name = os.path.split(file_name)
            # TODO
            file_name = file_name or media_file_name or ""

            if not os.path.isabs(file_name):
                directory = self.workdir / (directory or DEFAULT_DOWNLOAD_DIR)

            if not file_name:
                guessed_extension = self.guess_extension(mime_type)

                if file_type in PHOTO_TYPES:
                    extension = ".jpg"
                elif file_type == FileType.VOICE:
                    extension = ".ogg"
                elif file_type in (
                    FileType.VIDEO,
                    FileType.ANIMATION,
                    FileType.VIDEO_NOTE,
                ):
                    extension = ".mp4"
                elif file_type == FileType.DOCUMENT:
                    extension = ".zip"
                elif file_type == FileType.STICKER:
                    extension = ".webp"
                elif file_type == FileType.AUDIO:
                    extension = ".mp3"
                else:
                    extension = ".unknown"

                file_name = "{}_{}_{}{}".format(
                    FileType(file_id_obj.file_type).name.lower(),
                    (date or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S"),
                    self.rnd_id(),
                    guessed_extension or extension,
                )

            downloader = self.handle_download(
                (
                    file_id_obj,
                    directory,
                    file_name,
                    in_memory,
                    file_size,
                    progress,
                    progress_args,
                ),
            )

            if block:
                dledmedia.append(await downloader)
            else:
                utils.run_in_background(downloader, utils.get_event_loop())

        return (
            types.List(dledmedia)
            if block and len(dledmedia) > 1
            else dledmedia[0]
            if block and len(dledmedia) == 1
            else None
        )
