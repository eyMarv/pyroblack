from __future__ import annotations

import pyrogram
from pyrogram import enums, types


class GetChatAdministrators:
    async def get_chat_administrators(
        self: pyrogram.Client,
        chat_id: int | str,
    ) -> list[types.ChatMember]:
        """Get a list of administrators in a chat."""
        administrators = []
        async for member in self.get_chat_members(
            chat_id,
            filter=enums.ChatMembersFilter.ADMINISTRATORS,
        ):
            if member.status in {
                enums.ChatMemberStatus.OWNER,
                enums.ChatMemberStatus.ADMINISTRATOR,
            }:
                administrators.append(member)
        return administrators
