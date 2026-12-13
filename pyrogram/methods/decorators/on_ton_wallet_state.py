from typing import Callable

import pyrogram
from pyrogram.filters import Filter


class OnTonWalletState:
    def on_ton_wallet_state(
        self=None,
        filters=None,
        group: int = 0,
    ) -> Callable:
        """Decorator for handling changes of the current user TON wallet.

        Parameters
        ----------
            filters (:obj:`~pyrogram.filters`, *optional*):
                Pass one or more filters to allow only a subset of updates to be passed in your function.

            group (``int``, *optional*):
                The group identifier, defaults to 0.
        """

        def decorator(func: Callable) -> Callable:
            if isinstance(self, pyrogram.Client):
                self.add_handler(
                    pyrogram.handlers.TonWalletStateHandler(func, filters),
                    group,
                )
            elif isinstance(self, Filter) or self is None:
                if not hasattr(func, "handlers"):
                    func.handlers = []

                func.handlers.append(
                    (
                        pyrogram.handlers.TonWalletStateHandler(func, self),
                        group if filters is None else filters,
                    ),
                )

            return func

        return decorator
