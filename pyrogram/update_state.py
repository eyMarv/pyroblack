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

import logging
import time
from datetime import datetime

from pyrogram import raw, utils
from pyrogram.errors import (
    ChannelPrivate,
    PersistentTimestampInvalid,
    PersistentTimestampOutdated,
)

log = logging.getLogger(__name__)


class UpdateStateMachine:
    """Owns pts/qts/date/seq state, batching, persistence and recovery.

    State is committed only after the dispatcher accepts the corresponding
    update. The machine tracks high-water marks in memory so a late or older
    batch cannot regress persisted pts/qts, and it owns too-long recovery
    markers instead of scattering them across the client object.
    """

    def __init__(self, client) -> None:
        self.client = client
        self.state_marks = {}
        self.recovering = set()

    async def save(self, state) -> None:
        """Persist update state without moving pts/qts backwards."""
        client = self.client
        if isinstance(state, int):
            self.state_marks.pop(state, None)
            await client.storage.update_state(state)
            return

        state_id, pts, qts = state[:3]
        known_pts, known_qts = self.state_marks.get(state_id, (None, None))

        if pts is not None and known_pts is not None and pts < known_pts:
            pts = None

        if qts is not None and known_qts is not None and qts < known_qts:
            qts = None

        if (
            pts is None
            and qts is None
            and (state[1] is not None or state[2] is not None)
        ):
            return

        self.state_marks[state_id] = (
            known_pts if pts is None else pts,
            known_qts if qts is None else qts,
        )

        await client.storage.update_state((state_id, pts, qts) + tuple(state[3:]))

    async def handle(self, updates) -> None:
        client = self.client
        client.last_update_time = datetime.now()
        client._last_update_monotonic = time.monotonic()

        if isinstance(updates, (raw.types.Updates, raw.types.UpdatesCombined)):
            is_min = any(
                (
                    await client.fetch_peers(updates.users),
                    await client.fetch_peers(updates.chats),
                )
            )

            users = {u.id: u for u in updates.users}
            chats = {c.id: c for c in updates.chats}

            # Batch state writes, but commit them only after the corresponding
            # update was accepted by the dispatcher. A crash before commit can
            # replay; a crash after committing an unaccepted update cannot.
            pending_states = {}
            dropped_state_keys = set()
            too_long = {}

            for update in updates.updates:
                channel_id = getattr(
                    getattr(
                        getattr(
                            update,
                            "message",
                            None,
                        ),
                        "peer_id",
                        None,
                    ),
                    "channel_id",
                    None,
                ) or getattr(update, "channel_id", None)

                pts = getattr(update, "pts", None)
                pts_count = getattr(update, "pts_count", None)
                qts = getattr(update, "qts", None)
                state_key = utils.get_channel_id(channel_id) if channel_id else 0

                if isinstance(update, raw.types.UpdateChannelTooLong):
                    too_long[state_key] = pts

                if isinstance(update, raw.types.UpdateNewChannelMessage) and is_min:
                    message = update.message

                    if not isinstance(message, raw.types.MessageEmpty):
                        try:
                            diff = await client.invoke(
                                raw.functions.updates.GetChannelDifference(
                                    channel=await client.resolve_peer(
                                        utils.get_channel_id(channel_id)
                                    ),
                                    filter=raw.types.ChannelMessagesFilter(
                                        ranges=[
                                            raw.types.MessageRange(
                                                min_id=update.message.id,
                                                max_id=update.message.id,
                                            )
                                        ],
                                    ),
                                    pts=pts - pts_count,
                                    limit=pts,
                                    force=False,
                                ),
                            )
                        except (
                            ChannelPrivate,
                            PersistentTimestampOutdated,
                            PersistentTimestampInvalid,
                            TimeoutError,
                        ):
                            pass
                        else:
                            if not isinstance(
                                diff, raw.types.updates.ChannelDifferenceEmpty
                            ):
                                users.update({u.id: u for u in diff.users})
                                chats.update({c.id: c for c in diff.chats})

                accepted = await client.dispatcher.enqueue_update(update, users, chats)

                if not accepted:
                    if pts:
                        dropped_state_keys.add(state_key)
                    if qts:
                        dropped_state_keys.add(0)
                    continue

                if not isinstance(update, raw.types.UpdateChannelTooLong) and pts:
                    known = pending_states.get(
                        state_key,
                        (state_key, None, None, updates.date, updates.seq),
                    )

                    if known[1] is None or pts > known[1]:
                        pending_states[state_key] = (state_key, pts) + known[2:]

                if qts:
                    known = pending_states.get(
                        0,
                        (0, None, None, updates.date, updates.seq),
                    )

                    if known[2] is None or qts > known[2]:
                        pending_states[0] = known[:2] + (qts,) + known[3:]

            for state in pending_states.values():
                if state[0] not in dropped_state_keys:
                    await client._save_update_state(state)

            for key, pts in too_long.items():
                client._recover_too_long(key, pts)
        elif isinstance(
            updates, (raw.types.UpdateShortMessage, raw.types.UpdateShortChatMessage)
        ):
            stored_qts = self.state_marks.get(0, (None, None))[1]
            diff = await client.invoke(
                raw.functions.updates.GetDifference(
                    pts=updates.pts - updates.pts_count,
                    date=updates.date,
                    qts=stored_qts or 0,
                ),
            )

            accepted = True

            new_messages = getattr(diff, "new_messages", [])
            other_updates = getattr(diff, "other_updates", [])

            if new_messages:
                accepted = await client.dispatcher.enqueue_update(
                    raw.types.UpdateNewMessage(
                        message=new_messages[0],
                        pts=updates.pts,
                        pts_count=updates.pts_count,
                    ),
                    {u.id: u for u in getattr(diff, "users", [])},
                    {c.id: c for c in getattr(diff, "chats", [])},
                )
            elif other_updates:  # The other_updates list can be empty
                accepted = await client.dispatcher.enqueue_update(
                    other_updates[0], {}, {}
                )

            if accepted:
                await client._save_update_state(
                    (
                        0,
                        updates.pts,
                        None,
                        updates.date,
                        None,
                    ),
                )
        elif isinstance(updates, raw.types.UpdateShort):
            accepted = await client.dispatcher.enqueue_update(updates.update, {}, {})

            qts = getattr(updates.update, "qts", None)

            if qts and accepted:
                await client._save_update_state((0, None, qts, updates.date, None))
        elif isinstance(updates, raw.types.UpdatesTooLong):
            client._recover_too_long(0, None)

    def recover_too_long(self, key, pts) -> None:
        client = self.client
        if key in self.recovering:
            return

        known_pts = self.state_marks.get(key, (None, None))[0]

        if pts is not None and known_pts is not None and known_pts >= pts:
            return

        self.recovering.add(key)
        utils.run_in_background(self.recover_too_long_state(key, pts), client.loop)

    async def recover_too_long_state(self, key, pts) -> None:
        client = self.client
        try:
            if key in self.state_marks:
                await client.recover_gaps(key)
            elif key == 0:
                state = await client.invoke(raw.functions.updates.GetState())
                await client._save_update_state(
                    (0, state.pts, state.qts, state.date, state.seq)
                )
            elif pts is not None:
                await client._save_update_state((key, pts, None, None, None))
        except Exception:
            log.exception("Recovery after too-long update failed for %s", key)
        finally:
            self.recovering.discard(key)
