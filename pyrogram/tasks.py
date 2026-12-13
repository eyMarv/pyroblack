#  Pyroblack - Telegram MTProto API Client Library for Python
#  Copyright (C) 2017-2024 Dan <https://github.com/delivrance>
#  Copyright (C) 2024-present eyMarv <https://github.com/eyMarv>
#  Maintainer: irisXDR <https://github.com/irisXDR>
#
#  This file is part of Pyroblack.
#
#  Pyroblack is free software: you can redistribute it and/or modify
#  it under the terms of the GNU Lesser General Public License as published
#  by the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Pyroblack is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU Lesser General Public License for more details.
#
#  Pyroblack is a continuation fork of Pyrogram <https://github.com/pyrogram/pyrogram>
#
#  You should have received a copy of the GNU Lesser General Public License
#  along with Pyroblack.  If not, see <http://www.gnu.org/licenses/>.

from __future__ import annotations

import asyncio
import logging

log = logging.getLogger(__name__)


class BackgroundTasks:
    """Strongly owned fire-and-forget asyncio tasks.

    asyncio only weakly references tasks. This owner keeps every task alive
    until completion, consumes and records exceptions, exposes simple counters,
    and provides a bounded cooperative cancellation path for shutdown.
    """

    def __init__(self, name: str = "background") -> None:
        self.name = name
        self.tasks: set[asyncio.Task] = set()
        self.created_count = 0
        self.failed_count = 0
        self.cancelled_count = 0

    def create(
        self,
        coro,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> asyncio.Task:
        task = (loop or asyncio.get_event_loop()).create_task(coro)
        self.created_count += 1
        self.tasks.add(task)
        task.add_done_callback(self._done)
        return task

    def _done(self, task: asyncio.Task) -> None:
        self.tasks.discard(task)
        if task.cancelled():
            self.cancelled_count += 1
            return
        exc = task.exception()
        if exc is not None:
            self.failed_count += 1
            log.error("%s task failed: %s", self.name, exc, exc_info=exc)

    @property
    def pending_count(self) -> int:
        return len(self.tasks)

    async def cancel_all(self, timeout: float = 5) -> None:
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*tasks, return_exceptions=True),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                log.warning(
                    "%s shutdown timed out with %d task(s) still pending",
                    self.name,
                    sum(not task.done() for task in tasks),
                )
