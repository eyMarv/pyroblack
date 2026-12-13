from __future__ import annotations

import pyrogram
from pyrogram import raw


class DeleteWelcomeMessage:
    async def delete_welcome_message(
        self: pyrogram.Client,
        chat_id: int | str,
        message_id: int,
    ) -> bool:
        """Delete one stored ephemeral welcome message."""
        return bool(
            await self.invoke(
                raw.functions.ephemeral.DeleteWelcomeMessage(
                    peer=await self.resolve_peer(chat_id),
                    id=message_id,
                ),
            ),
        )
