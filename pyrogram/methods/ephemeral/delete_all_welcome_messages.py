from __future__ import annotations

import pyrogram
from pyrogram import raw


class DeleteAllWelcomeMessages:
    async def delete_all_welcome_messages(
        self: pyrogram.Client,
        chat_id: int | str,
    ) -> bool:
        """Delete every stored ephemeral welcome message in a chat."""
        return bool(
            await self.invoke(
                raw.functions.ephemeral.DeleteAllWelcomeMessages(
                    peer=await self.resolve_peer(chat_id),
                ),
            ),
        )
