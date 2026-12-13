from pyrogram import raw

from ..object import Object


class InputStarsTransaction(Object):
    """Reference to a Telegram Stars transaction."""

    def __init__(self, *, id: str, is_refund: bool | None = None):
        super().__init__()
        self.id = id
        self.is_refund = is_refund

    async def write(self):
        return raw.types.InputStarsTransaction(
            id=self.id,
            refund=self.is_refund,
        )
