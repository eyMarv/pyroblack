from datetime import datetime
from typing import Optional

from pyrogram import raw, types, utils

from ..object import Object


def _parse_transaction_peer(client, peer, users, chats):
    if isinstance(peer, raw.types.StarsTransactionPeer):
        raw_peer = peer.peer
        peer_id = utils.get_raw_peer_id(raw_peer)
        if isinstance(raw_peer, raw.types.PeerUser):
            return types.User._parse(client, users.get(peer_id))
        raw_chat = chats.get(peer_id)
        return types.Chat._parse_chat(client, raw_chat) if raw_chat else None
    return None


class StarsTransaction(Object):
    """A Telegram Stars transaction."""

    def __init__(
        self,
        *,
        id: str,
        amount: "types.StarAmount",
        date: datetime,
        peer=None,
        peer_type: Optional[str] = None,
        is_refund: bool | None = None,
        is_pending: bool | None = None,
        is_failed: bool | None = None,
        is_gift: bool | None = None,
        is_reaction: bool | None = None,
        title: str | None = None,
        description: str | None = None,
        transaction_date: datetime | None = None,
        transaction_url: str | None = None,
        payload: str | bytes | None = None,
        message_id: int | None = None,
        subscription_period: int | None = None,
        giveaway_post_id: int | None = None,
        paid_messages: int | None = None,
        premium_gift_months: int | None = None,
    ):
        super().__init__()
        self.id = id
        self.amount = amount
        self.stars = (
            (amount.star_count or 0) + (amount.nanostar_count or 0) / 1e9
            if amount is not None
            else None
        )
        self.date = date
        self.peer = peer
        self.chat = peer
        self.peer_type = peer_type
        self.is_refund = is_refund
        self.is_pending = is_pending
        self.is_failed = is_failed
        self.is_gift = is_gift
        self.is_reaction = is_reaction
        self.title = title
        self.description = description
        self.transaction_date = transaction_date
        self.transaction_url = transaction_url
        self.payload = payload
        self.message_id = message_id
        self.subscription_period = subscription_period
        self.giveaway_post_id = giveaway_post_id
        self.paid_messages = paid_messages
        self.premium_gift_months = premium_gift_months

    @staticmethod
    def _parse(client, transaction: "raw.types.StarsTransaction", users, chats) -> "StarsTransaction":
        try:
            payload = transaction.bot_payload.decode()
        except (UnicodeDecodeError, AttributeError):
            payload = transaction.bot_payload

        return StarsTransaction(
            id=transaction.id,
            amount=types.StarAmount._parse(transaction.amount),
            date=utils.timestamp_to_datetime(transaction.date),
            peer=_parse_transaction_peer(client, transaction.peer, users, chats),
            peer_type=type(transaction.peer).__name__,
            is_refund=transaction.refund,
            is_pending=transaction.pending,
            is_failed=transaction.failed,
            is_gift=transaction.gift,
            is_reaction=transaction.reaction,
            title=transaction.title,
            description=transaction.description,
            transaction_date=utils.timestamp_to_datetime(transaction.transaction_date),
            transaction_url=transaction.transaction_url,
            payload=payload,
            message_id=transaction.msg_id,
            subscription_period=transaction.subscription_period,
            giveaway_post_id=transaction.giveaway_post_id,
            paid_messages=transaction.paid_messages,
            premium_gift_months=transaction.premium_gift_months,
        )
