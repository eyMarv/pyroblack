from __future__ import annotations

import pyrogram
from pyrogram import enums, types, utils

from .edit_ephemeral_message import edit_ephemeral


class EditEphemeralMessageCaption:
    async def edit_ephemeral_message_caption(
        self: pyrogram.Client,
        chat_id: int | str,
        receiver_id: int | str,
        message_id: int,
        caption: str,
        parse_mode: enums.ParseMode | None = None,
        caption_entities: list[types.MessageEntity] | None = None,
        show_caption_above_media: bool | None = None,
        reply_markup: types.InlineKeyboardMarkup | object | None = object,
        welcome: bool | None = None,
    ) -> types.Message | None:
        """Edit the caption of an ephemeral media message."""
        message, entities = (
            await utils.parse_text_entities(self, caption, parse_mode, caption_entities)
        ).values()
        return await edit_ephemeral(
            self,
            chat_id,
            receiver_id,
            message_id,
            message=message,
            entities=entities,
            reply_markup=reply_markup,
            show_caption_above_media=show_caption_above_media,
            welcome=welcome,
        )
