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

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pyrogram

log = logging.getLogger(__name__)


class Initialize:
    async def initialize(
        self: "pyrogram.Client",
    ) -> None:
        """Initialize the client by starting up workers.

        This method will start updates and download workers.
        It will also load plugins and start the internal dispatcher.

        Raises:
            ConnectionError: In case you try to initialize a disconnected client or in case you try to initialize an already initialized client.

        """
        if not self.is_connected:
            msg = "Can't initialize a disconnected client"
            raise ConnectionError(msg)

        if self.is_initialized:
            msg = "Client is already initialized"
            raise ConnectionError(msg)

        self.load_plugins()

        try:
            await self.dispatcher.start()

            if not self.no_updates:
                self.updates_watchdog_task = self.loop.create_task(
                    self.updates_watchdog()
                )

            # Idle media sessions cost a socket apiece; the reaper retires pool
            # members that have done no work for MEDIA_SESSION_IDLE_TIMEOUT.
            if self.media_pool_reaper_task is None:
                self.media_pool_reaper_task = self.loop.create_task(
                    self.media_pool_reaper()
                )
        except BaseException:
            # ``is_initialized`` is still false, so terminate() would refuse to
            # clean up whatever partially started. Roll it back here.
            for name in ("updates_watchdog_task", "media_pool_reaper_task"):
                task = getattr(self, name)

                if task is not None:
                    task.cancel()
                    try:
                        await task
                    except (Exception, asyncio.CancelledError):
                        pass
                    setattr(self, name, None)

            try:
                await self.dispatcher.stop()
            except Exception:
                log.exception("Error stopping dispatcher after failed initialize")

            raise

        self.is_initialized = True
