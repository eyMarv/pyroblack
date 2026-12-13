from __future__ import annotations

import pyrogram
from pyrogram import raw, types


async def edit_ephemeral(
    client: pyrogram.Client,
    chat_id: int | str,
    receiver_id: int | str,
    message_id: int,
    *,
    message: str | None = None,
    entities: list[raw.base.MessageEntity] | None = None,
    media: raw.base.InputMedia | None = None,
    reply_markup: types.InlineKeyboardMarkup | object | None = object,
    show_caption_above_media: bool | None = None,
    welcome: bool | None = None,
) -> types.Message | None:
    markup = (
        None
        if reply_markup is object or reply_markup is None
        else await reply_markup.write(client)
    )

    r = await client.invoke(
        raw.functions.ephemeral.EditMessage(
            peer=await client.resolve_peer(chat_id),
            receiver_id=await client.resolve_peer(receiver_id),
            id=message_id,
            message=message,
            entities=entities or None,
            media=media,
            reply_markup=markup,
            invert_media=show_caption_above_media,
            welcome=welcome,
        ),
    )

    for update in getattr(r, "updates", []):
        if isinstance(update, raw.types.UpdateEditEphemeralMessage):
            return await types.Message._parse(
                client,
                update.message,
                {i.id: i for i in getattr(r, "users", [])},
                {i.id: i for i in getattr(r, "chats", [])},
            )
    return None
