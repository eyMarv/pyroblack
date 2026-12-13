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
from typing import Iterable, Optional, Tuple, Union

import pyrogram
from pyrogram import raw
from pyrogram.errors import (
    ChannelInvalid,
    ChannelPrivate,
    PeerIdInvalid,
    PersistentTimestampInvalid,
    PersistentTimestampOutdated,
)
from pyrogram.utils import MIN_MONOFORUM_CHANNEL_ID

log = logging.getLogger(__name__)


class RecoverGaps:
    MAX_STALE_TIMESTAMP_RETRIES = 3

    async def recover_gaps(
        self: "pyrogram.Client",
        ids: Optional[Union[int, Iterable[int]]] = None,
    ) -> Tuple[int, int]:
        """Restore updates missed while the client was offline or overloaded.

        ``ids`` may select one state key, several keys, or omit the argument to
        recover every known key. Key ``0`` is private/other account state;
        negative keys are channels.
        """
        message_updates_counter = 0
        other_updates_counter = 0

        states = await self.storage.update_state()

        if ids is not None:
            wanted = {ids} if isinstance(ids, int) else set(ids)
            states = [state for state in states or () if state[0] in wanted]

        if not states:
            log.info("No states found, skipping recovery")
            return (message_updates_counter, other_updates_counter)

        log.info("Started gaps recovering...")

        for local_state in states:
            id, local_pts, local_qts, local_date, local_seq = local_state

            if local_pts is None and (id != 0 or local_qts is None):
                continue

            stale_attempts = 0
            unusable = False
            failed = False

            while True:
                try:
                    if local_pts is None:
                        state = await self.invoke(raw.functions.updates.GetState())
                        local_pts, local_date, local_seq = (
                            state.pts,
                            state.date,
                            state.seq,
                        )

                    request = (local_pts, local_qts)

                    diff = await self.invoke(
                        raw.functions.updates.GetChannelDifference(
                            channel=await self.resolve_peer(id),
                            filter=raw.types.ChannelMessagesFilterEmpty(),
                            pts=local_pts,
                            limit=10000,
                            force=False,
                        )
                        if id < 0 or id > MIN_MONOFORUM_CHANNEL_ID
                        else raw.functions.updates.GetDifference(
                            pts=local_pts,
                            date=local_date,
                            qts=local_qts or 0,
                        ),
                    )
                except (ChannelPrivate, ChannelInvalid, PeerIdInvalid):
                    unusable = True
                    break
                except (PersistentTimestampOutdated, PersistentTimestampInvalid) as e:
                    stale_attempts += 1

                    if stale_attempts >= RecoverGaps.MAX_STALE_TIMESTAMP_RETRIES:
                        log.info(
                            "Dropping the stored state of %s: %s after %s attempts",
                            id,
                            e.ID,
                            stale_attempts,
                        )
                        unusable = True
                        break

                    await asyncio.sleep(stale_attempts)
                    continue
                except Exception:
                    # Recovery normally runs during dispatcher startup. One
                    # unavailable peer must not prevent every later peer, or
                    # the client itself, from starting. Keep its state so the
                    # next start tries again.
                    log.exception("Gap recovery failed for %s", id)
                    failed = True
                    break

                if isinstance(diff, raw.types.updates.DifferenceEmpty):
                    await self._save_update_state(
                        (id, local_pts, local_qts, diff.date, diff.seq),
                    )
                    break
                if isinstance(diff, raw.types.updates.DifferenceTooLong):
                    local_pts = diff.pts
                    await self._save_update_state(
                        (id, local_pts, local_qts, local_date, local_seq),
                    )
                    continue
                if isinstance(diff, raw.types.updates.Difference):
                    local_pts = diff.state.pts
                    local_qts = diff.state.qts
                    local_date = diff.state.date
                    local_seq = diff.state.seq
                elif isinstance(diff, raw.types.updates.DifferenceSlice):
                    local_pts = diff.intermediate_state.pts
                    local_qts = diff.intermediate_state.qts
                    local_date = diff.intermediate_state.date
                    local_seq = diff.intermediate_state.seq
                elif isinstance(diff, raw.types.updates.ChannelDifferenceEmpty):
                    await self._save_update_state(
                        (id, diff.pts, local_qts, local_date, local_seq),
                    )
                    break
                elif isinstance(diff, raw.types.updates.ChannelDifferenceTooLong):
                    local_pts = diff.dialog.pts
                    await self._save_update_state(
                        (id, local_pts, local_qts, local_date, local_seq),
                    )
                    continue
                elif isinstance(diff, raw.types.updates.ChannelDifference):
                    local_pts = diff.pts

                users = {i.id: i for i in diff.users}
                chats = {i.id: i for i in diff.chats}

                for message in diff.new_messages:
                    message_updates_counter += 1
                    await self.dispatcher.enqueue_update(
                        raw.types.UpdateNewMessage(
                            message=message,
                            pts=local_pts,
                            pts_count=-1,
                        ),
                        users,
                        chats,
                    )

                for update in diff.other_updates:
                    other_updates_counter += 1
                    await self.dispatcher.enqueue_update(update, users, chats)

                if isinstance(diff, raw.types.updates.Difference):
                    break

                if isinstance(diff, raw.types.updates.ChannelDifference) and diff.final:
                    break

                if (local_pts, local_qts) == request:
                    break

            if failed:
                continue

            if unusable:
                await self._save_update_state(id)
                continue

            await self._save_update_state(
                (id, local_pts, local_qts, local_date, local_seq),
            )

        log.info(
            "Recovered %s messages and %s updates",
            message_updates_counter,
            other_updates_counter,
        )
        return (message_updates_counter, other_updates_counter)
