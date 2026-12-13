from __future__ import annotations

import pyrogram
from pyrogram import enums, raw, types, utils


class EditEphemeralMessageText:
    async def edit_ephemeral_message_text(
        self: pyrogram.Client,
        chat_id: int | str,
        receiver_id: int | str,
        message_id: int,
        text: str,
        parse_mode: enums.ParseMode | None = None,
        entities: list[types.MessageEntity] | None = None,
        reply_markup: types.InlineKeyboardMarkup | None = None,
    ) -> types.Message | None:
        """Edit the text of an ephemeral message."""
        plain_text, entities = (
            await utils.parse_text_entities(self, text, parse_mode, entities)
        ).values()

        r = await self.invoke(
            raw.functions.ephemeral.EditMessage(
                peer=await self.resolve_peer(chat_id),
                receiver_id=await self.resolve_peer(receiver_id),
                id=message_id,
                message=plain_text,
                entities=entities or None,
                reply_markup=await reply_markup.write(self) if reply_markup else None,
            ),
        )

        for update in getattr(r, "updates", []):
            if isinstance(update, raw.types.UpdateEditEphemeralMessage):
                return await types.Message._parse(
                    self,
                    update.message,
                    {i.id: i for i in getattr(r, "users", [])},
                    {i.id: i for i in getattr(r, "chats", [])},
                )
        return None
