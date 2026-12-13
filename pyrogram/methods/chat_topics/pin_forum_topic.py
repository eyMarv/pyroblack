from __future__ import annotations

import pyrogram


class PinForumTopic:
    async def pin_forum_topic(
        self: pyrogram.Client,
        chat_id: int | str,
        message_thread_id: int,
    ) -> bool:
        """Pin a forum topic."""
        return await self.toggle_forum_topic_is_pinned(
            chat_id,
            message_thread_id,
            True,
        )
