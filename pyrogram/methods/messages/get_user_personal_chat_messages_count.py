from __future__ import annotations

import pyrogram
from pyrogram import raw


class GetUserPersonalChatMessagesCount:
    async def get_user_personal_chat_messages_count(
        self: pyrogram.Client,
        user_id: int | str,
    ) -> int:
        """Get the number of messages in a user's personal channel chat."""
        r = await self.invoke(
            raw.functions.messages.GetPersonalChannelHistory(
                user_id=await self.resolve_peer(user_id),
                limit=1,
                max_id=0,
                min_id=0,
                hash=0,
            ),
            sleep_threshold=60,
        )
        return int(getattr(r, "count", len(getattr(r, "messages", []))))
