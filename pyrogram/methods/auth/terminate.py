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

import pyrogram
from pyrogram import raw

log = logging.getLogger(__name__)


class Terminate:
    async def terminate(
        self: "pyrogram.Client",
        clear_handlers: bool = True,
    ) -> None:
        """Terminate the client by shutting down workers.

        This method does the opposite of :meth:`~pyrogram.Client.initialize`.
        Cleanup runs in parallel where possible and is bounded so a wedged
        handler or media session cannot park shutdown forever.
        """
        if not self.is_initialized:
            msg = "Client is already terminated"
            raise ConnectionError(msg)

        async def wait_task(task, name: str) -> None:
            if task is None:
                return

            try:
                await asyncio.wait_for(task, timeout=5)
            except asyncio.TimeoutError:
                log.warning("%s timed out during terminate; cancelling", name)
                task.cancel()
                try:
                    await task
                except (Exception, asyncio.CancelledError):
                    pass
            except Exception:
                pass

        async def cleanup() -> None:
            if self.takeout_id:
                await self.invoke(raw.functions.account.FinishTakeoutSession())
                log.info("Takeout session %s finished", self.takeout_id)

            await self.storage.save()
            await self.dispatcher.stop(clear_handlers=clear_handlers)

            self.media_pool_reaper_event.set()
            await wait_task(self.media_pool_reaper_task, "Media pool reaper")
            self.media_pool_reaper_task = None
            self.media_pool_reaper_event.clear()
            self._media_pool_demand.clear()

            sessions = []
            seen = set()
            for session in [
                *self.media_sessions.values(),
                *(s for pool in self.media_session_pools.values() for s in pool),
            ]:
                if id(session) not in seen:
                    seen.add(id(session))
                    sessions.append(session)

            if sessions:
                results = await asyncio.gather(
                    *(session.stop() for session in sessions),
                    return_exceptions=True,
                )
                for result in results:
                    if isinstance(result, Exception):
                        log.warning("Error stopping media session: %s", result)

            self.media_sessions.clear()
            self.media_session_pools.clear()

            self.updates_watchdog_event.set()
            await wait_task(self.updates_watchdog_task, "Updates watchdog")
            self.updates_watchdog_task = None
            self.updates_watchdog_event.clear()

            self.is_initialized = False

        try:
            await asyncio.wait_for(cleanup(), timeout=15)
        except asyncio.TimeoutError:
            msg = "Client termination timed out after 15 seconds"
            raise TimeoutError(msg) from None
