from __future__ import annotations

import pyrogram
from pyrogram import types, utils

from .edit_ephemeral_message import edit_ephemeral


class EditEphemeralMessageMedia:
    async def edit_ephemeral_message_media(
        self: pyrogram.Client,
        chat_id: int | str,
        receiver_id: int | str,
        message_id: int,
        media: types.InputMedia,
        reply_markup: types.InlineKeyboardMarkup | object | None = object,
        welcome: bool | None = None,
    ) -> types.Message | None:
        """Edit the media of an ephemeral message, uploading local media first."""
        message, entities = None, None
        if media.caption is not None:
            message, entities = (
                await utils.parse_text_entities(
                    self,
                    media.caption,
                    media.parse_mode,
                    media.caption_entities,
                )
            ).values()

        raw_media, show_caption_above_media = await media.write(self, chat_id)
        return await edit_ephemeral(
            self,
            chat_id,
            receiver_id,
            message_id,
            message=message,
            entities=entities,
            media=raw_media,
            reply_markup=reply_markup,
            show_caption_above_media=show_caption_above_media,
            welcome=welcome,
        )
