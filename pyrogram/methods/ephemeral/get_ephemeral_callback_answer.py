from __future__ import annotations

import pyrogram
from pyrogram import raw


class GetEphemeralCallbackAnswer:
    async def get_ephemeral_callback_answer(
        self: pyrogram.Client,
        chat_id: int | str,
        message_id: int,
        data: bytes | None = None,
    ) -> raw.base.messages.BotCallbackAnswer:
        """Fetch the bot callback answer attached to an ephemeral message button."""
        return await self.invoke(
            raw.functions.ephemeral.GetCallbackAnswer(
                peer=await self.resolve_peer(chat_id),
                id=message_id,
                data=data,
            ),
        )
