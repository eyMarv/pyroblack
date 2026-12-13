#  Pyroblack - Telegram MTProto API Client Library for Python
#  Copyright (C) 2017-2024 Dan <https://github.com/delivrance>
#  Copyright (C) 2024-present eyMarv <https://github.com/eyMarv>
#  Maintainer: irisXDR <https://github.com/irisXDR>

from __future__ import annotations

from collections.abc import Iterable

import pyrogram
from pyrogram import raw


class DeleteScheduledMessages:
    async def delete_scheduled_messages(
        self: pyrogram.Client,
        chat_id: int | str,
        id: int | Iterable[int],
    ) -> bool:
        """Delete one or more scheduled messages.

        Parameters
        ----------
            chat_id (``int`` | ``str``):
                Unique identifier or username of the target chat.

            id (``int`` | Iterable of ``int``):
                Scheduled message identifier(s) to delete.

        Returns
        -------
            ``bool``: True when Telegram confirms deletion.
        """
        r = await self.invoke(
            raw.functions.messages.DeleteScheduledMessages(
                peer=await self.resolve_peer(chat_id),
                id=[id] if isinstance(id, int) else list(id),
            ),
        )
        return any(
            isinstance(i, raw.types.UpdateDeleteScheduledMessages)
            for i in r.updates
        )
