from typing import Callable

import pyrogram
from pyrogram.filters import Filter


class OnSharedWidgetQuery:
    def on_shared_widget_query(
        self=None,
        filters=None,
        group: int = 0,
    ) -> Callable:
        """Decorator for handling queries from shared widgets.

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
                    pyrogram.handlers.SharedWidgetQueryHandler(func, filters),
                    group,
                )
            elif isinstance(self, Filter) or self is None:
                if not hasattr(func, "handlers"):
                    func.handlers = []

                func.handlers.append(
                    (
                        pyrogram.handlers.SharedWidgetQueryHandler(func, self),
                        group if filters is None else filters,
                    ),
                )

            return func

        return decorator
