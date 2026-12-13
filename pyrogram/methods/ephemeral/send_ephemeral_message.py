from __future__ import annotations

import pyrogram
from pyrogram import enums, raw, types, utils


class SendEphemeralMessage:
    async def send_ephemeral_message(
        self: pyrogram.Client,
        chat_id: int | str,
        receiver_id: int | str,
        text: str,
        parse_mode: enums.ParseMode | None = None,
        entities: list[types.MessageEntity] | None = None,
        reply_parameters: types.ReplyParameters | None = None,
        reply_markup: types.InlineKeyboardMarkup | types.ReplyKeyboardMarkup | types.ReplyKeyboardRemove | types.ForceReply | None = None,
        query_id: int | None = None,
        welcome: bool | None = None,
    ) -> types.Message | None:
        """Send an ephemeral message visible only to ``receiver_id`` in a chat."""
        plain_text, entities = (
            await utils.parse_text_entities(self, text, parse_mode, entities)
        ).values()

        r = await self.invoke(
            raw.functions.ephemeral.SendMessage(
                peer=await self.resolve_peer(chat_id),
                receiver_id=await self.resolve_peer(receiver_id),
                message=plain_text,
                random_id=self.rnd_id(),
                entities=entities or None,
                reply_to=await utils._get_reply_message_parameters(self, None, reply_parameters),
                reply_markup=await reply_markup.write(self) if reply_markup else None,
                query_id=query_id,
                welcome=welcome,
            ),
        )

        for update in getattr(r, "updates", []):
            if isinstance(update, raw.types.UpdateNewEphemeralMessage):
                return await types.Message._parse(
                    self,
                    update.message,
                    {i.id: i for i in getattr(r, "users", [])},
                    {i.id: i for i in getattr(r, "chats", [])},
                )
        return None
