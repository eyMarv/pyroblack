from __future__ import annotations

import pyrogram
from pyrogram import raw


class ReportEphemeralMessage:
    async def report_ephemeral_message(
        self: pyrogram.Client,
        chat_id: int | str,
        message_id: int,
        option: bytes,
        message: str,
    ) -> raw.base.ReportResult:
        """Report an ephemeral message using Telegram's report option payload."""
        return await self.invoke(
            raw.functions.ephemeral.ReportMessage(
                peer=await self.resolve_peer(chat_id),
                id=message_id,
                option=option,
                message=message,
            ),
        )
