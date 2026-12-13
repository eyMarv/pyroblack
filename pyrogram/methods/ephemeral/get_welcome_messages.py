from __future__ import annotations

import pyrogram
from pyrogram import raw, types


class GetWelcomeMessages:
    async def get_welcome_messages(
        self: pyrogram.Client,
        chat_id: int | str,
    ) -> list[types.Message]:
        """Get the bot's stored ephemeral welcome messages for a chat."""
        r = await self.invoke(
            raw.functions.ephemeral.GetWelcomeMessages(
                peer=await self.resolve_peer(chat_id),
                hash=0,
            ),
        )
        if isinstance(r, raw.types.ephemeral.WelcomeMessagesNotModified):
            return []

        users = {i.id: i for i in getattr(r, "users", [])}
        chats = {i.id: i for i in getattr(r, "chats", [])}
        return [
            await types.Message._parse(self, message, users, chats)
            for message in getattr(r, "messages", [])
        ]
