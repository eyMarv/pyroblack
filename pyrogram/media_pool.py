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


class MediaPoolLease:
    """Owned lease on a client's persistent media-session pool.

    The lease contributes its concurrency demand independently of any single
    transfer result object. Demand is removed exactly once when the lease
    closes, even if pool construction fails or the transfer is cancelled.
    """

    def __init__(self, client, dc_id: int, size: int) -> None:
        self.client = client
        self.dc_id = dc_id
        self.size = size
        self.task: asyncio.Task | None = None
        self._closed = False

    async def __aenter__(self) -> asyncio.Task:
        demand = self.client._media_pool_demand
        demand[self.dc_id] = demand.get(self.dc_id, 0) + self.size
        self.task = asyncio.ensure_future(
            self.client._get_media_session_pool(
                self.dc_id,
                min(demand[self.dc_id], self.client.MEDIA_POOL_CAP),
            )
        )
        self.task.add_done_callback(
            lambda task: task.cancelled() or task.exception()
        )
        return self.task

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._closed:
            return
        self._closed = True
        demand = self.client._media_pool_demand
        remaining = demand.get(self.dc_id, self.size) - self.size
        if remaining > 0:
            demand[self.dc_id] = remaining
        else:
            demand.pop(self.dc_id, None)
