from __future__ import annotations

import pyrogram
from pyrogram import raw


class DeleteEphemeralMessage:
    async def delete_ephemeral_message(
        self: pyrogram.Client,
        chat_id: int | str,
        receiver_id: int | str,
        message_id: int,
    ) -> bool:
        """Delete an ephemeral message."""
        return bool(
            await self.invoke(
                raw.functions.ephemeral.DeleteMessage(
                    peer=await self.resolve_peer(chat_id),
                    receiver_id=await self.resolve_peer(receiver_id),
                    id=message_id,
                ),
            )
        )
