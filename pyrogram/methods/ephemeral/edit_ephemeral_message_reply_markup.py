from __future__ import annotations

import pyrogram
from pyrogram import types

from .edit_ephemeral_message import edit_ephemeral


class EditEphemeralMessageReplyMarkup:
    async def edit_ephemeral_message_reply_markup(
        self: pyrogram.Client,
        chat_id: int | str,
        receiver_id: int | str,
        message_id: int,
        reply_markup: types.InlineKeyboardMarkup | object | None = object,
        welcome: bool | None = None,
    ) -> types.Message | None:
        """Edit only the inline keyboard of an ephemeral message."""
        return await edit_ephemeral(
            self,
            chat_id,
            receiver_id,
            message_id,
            reply_markup=reply_markup,
            welcome=welcome,
        )
