#  Pyroblack - Telegram MTProto API Client Library for Python
#  Copyright (C) 2017-2024 Dan <https://github.com/delivrance>
#  Copyright (C) 2024-present eyMarv <https://github.com/eyMarv>
#  Maintainer: irisXDR <https://github.com/irisXDR>

from __future__ import annotations

from collections.abc import Iterable

import pyrogram
from pyrogram import raw, types


class SendScheduledMessages:
    async def send_scheduled_messages(
        self: pyrogram.Client,
        chat_id: int | str,
        id: int | Iterable[int],
    ) -> types.Message | list[types.Message] | None:
        """Send one or more scheduled messages immediately.

        Parameters
        ----------
            chat_id (``int`` | ``str``):
                Unique identifier or username of the target chat.

            id (``int`` | Iterable of ``int``):
                Scheduled message identifier(s) to send now.

        Returns
        -------
            :obj:`~pyrogram.types.Message` | list of :obj:`~pyrogram.types.Message` | ``None``
        """
        is_iterable = not isinstance(id, int)
        ids = list(id) if is_iterable else [id]

        r = await self.invoke(
            raw.functions.messages.SendScheduledMessages(
                peer=await self.resolve_peer(chat_id),
                id=ids,
            ),
        )

        users = {i.id: i for i in r.users}
        chats = {i.id: i for i in r.chats}
        messages = types.List()

        for i in r.updates:
            if isinstance(
                i,
                (raw.types.UpdateNewMessage, raw.types.UpdateNewChannelMessage),
            ):
                messages.append(
                    await types.Message._parse(self, i.message, users, chats)
                )

        if is_iterable:
            return messages
        return messages[0] if messages else None
