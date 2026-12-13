from pyrogram import types

from ..object import Object


class StarsStatus(Object):
    """Telegram Stars balance and transaction history."""

    def __init__(
        self,
        *,
        balance: "types.StarAmount",
        history: list["types.StarsTransaction"],
        next_offset: str | None = None,
    ):
        super().__init__()
        self.balance = balance
        self.balance_amount = (
            (balance.star_count or 0) + (balance.nanostar_count or 0) / 1e9
            if balance is not None
            else None
        )
        self.history = history
        self.next_offset = next_offset

    @staticmethod
    def _parse(client, stars_status) -> "StarsStatus":
        users = {user.id: user for user in stars_status.users}
        chats = {chat.id: chat for chat in stars_status.chats}
        return StarsStatus(
            balance=types.StarAmount._parse(stars_status.balance),
            history=[
                types.StarsTransaction._parse(client, transaction, users, chats)
                for transaction in stars_status.history or []
            ],
            next_offset=stars_status.next_offset,
        )
