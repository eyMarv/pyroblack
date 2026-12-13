from __future__ import annotations

import pyrogram


class UnpinForumTopic:
    async def unpin_forum_topic(
        self: pyrogram.Client,
        chat_id: int | str,
        message_thread_id: int,
    ) -> bool:
        """Unpin a forum topic."""
        return await self.toggle_forum_topic_is_pinned(
            chat_id,
            message_thread_id,
            False,
        )
