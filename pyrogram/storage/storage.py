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

import base64
import struct
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyrogram import raw

MISSING = object()


class Storage(ABC):
    """Abstract class for storage engines.

    Parameters
    ----------
        name (``str``):
            The name of the session.

    """

    OLD_SESSION_STRING_FORMAT = ">B?256sI?"
    OLD_SESSION_STRING_FORMAT_64 = ">B?256sQ?"
    SESSION_STRING_SIZE = 351
    SESSION_STRING_SIZE_64 = 356

    SESSION_STRING_FORMAT = ">BI?256sQ?"

    def __init__(self, name: str) -> None:
        self.name = name

    @abstractmethod
    async def open(self):
        """Opens the storage engine."""
        raise NotImplementedError

    @abstractmethod
    async def save(self):
        """Saves the current state of the storage engine."""
        raise NotImplementedError

    @abstractmethod
    async def close(self):
        """Closes the storage engine."""
        raise NotImplementedError

    @abstractmethod
    async def delete(self):
        """Deletes the storage file."""
        raise NotImplementedError

    @abstractmethod
    async def update_peers(
        self, peers: list[tuple[int, int, str, list[str] | None, str]]
    ) -> None:
        """Update the peers table with the provided information.

        Parameters
        ----------
            peers (``list[tuple[int, int, str, list[str] | None, str]]``):
                A list of tuples containing the
                information of the peers to be updated. Each tuple must contain the following
                information:
                - ``int``: The peer id.
                - ``int``: The peer access hash.
                - ``str``: The peer type (user, chat or channel).
                - ``list[str] | None``: The peer usernames (if any).
                - ``str``: The peer phone number (if any).

        """
        raise NotImplementedError

    @abstractmethod
    async def update_usernames(self, usernames: list[tuple[int, list[str]]]) -> None:
        """Update the usernames table with the provided information.

        Parameters
        ----------
            usernames (``list[tuple[int, list[str]]]``):
                A list of tuples containing the
                information of the usernames to be updated. Each tuple must contain the following
                information:
                - ``int``: The peer id.
                - list of ``str``: The peer username (if any).

        """
        raise NotImplementedError

    @abstractmethod
    async def update_state(
        self, update_state: tuple[int, int, int, int, int] = MISSING
    ) -> tuple[int, int, int, int, int]:
        """Get or set the update state of the current session.

        Parameters
        ----------
            update_state (``tuple[int, int, int, int, int]``):
                A tuple containing the update state to set.
                tuple must contain the following information:
                - ``int``: The id of the entity.
                - ``int``: The pts.
                - ``int``: The qts.
                - ``int``: The date.
                - ``int``: The seq.

        """
        raise NotImplementedError

    @abstractmethod
    async def get_peer_by_id(self, peer_id: int) -> "raw.base.InputPeer":
        """Retrieve a peer by its ID.

        Parameters
        ----------
            peer_id (``int``):
                The ID of the peer to retrieve.

        """
        raise NotImplementedError

    @abstractmethod
    async def get_peer_by_username(self, username: str) -> "raw.base.InputPeer":
        """Retrieve a peer by its username.

        Parameters
        ----------
            username (``str``):
                The username of the peer to retrieve.

        """
        raise NotImplementedError

    @abstractmethod
    async def get_peer_by_phone_number(self, phone_number: str) -> "raw.base.InputPeer":
        """Retrieve a peer by its phone number.

        Parameters
        ----------
            phone_number (``str``):
                The phone number of the peer to retrieve.

        """
        raise NotImplementedError

    @abstractmethod
    async def dc_id(self, value: int = MISSING) -> int:
        """Get or set the DC ID of the current session.

        Parameters
        ----------
            value (``int``, *optional*):
                The DC ID to set.

        """
        raise NotImplementedError

    @abstractmethod
    async def api_id(self, value: int = MISSING) -> int:
        """Get or set the API ID of the current session.

        Parameters
        ----------
            value (``int``, *optional*):
                The API ID to set.

        """
        raise NotImplementedError

    @abstractmethod
    async def test_mode(self, value: bool = MISSING) -> bool:
        """Get or set the test mode of the current session.

        Parameters
        ----------
            value (``bool``, *optional*):
                The test mode to set.

        """
        raise NotImplementedError

    @abstractmethod
    async def auth_key(self, value: bytes = MISSING) -> bytes:
        """Get or set the authorization key of the current session.

        Parameters
        ----------
            value (``bytes``, *optional*):
                The authorization key to set.

        """
        raise NotImplementedError

    @abstractmethod
    async def date(self, value: int = MISSING) -> int:
        """Get or set the date of the current session.

        Parameters
        ----------
            value (``int``, *optional*):
                The date to set.

        """
        raise NotImplementedError

    @abstractmethod
    async def user_id(self, value: int = MISSING) -> int:
        """Get or set the user ID of the current session.

        Parameters
        ----------
            value (``int``, *optional*):
                The user ID to set.

        """
        raise NotImplementedError

    @abstractmethod
    async def is_bot(self, value: bool = MISSING) -> bool:
        """Get or set the bot flag of the current session.

        Parameters
        ----------
            value (``bool``, *optional*):
                The bot flag to set.

        """
        raise NotImplementedError


    async def load_session_string(self, session_string: str) -> None:
        """Fill this storage from a PyroBlack/Pyrogram exported session string.

        Both the current user-id64 format and the two historical integer-width
        formats are accepted. Endpoint selection remains the client's normal
        datacenter/config responsibility because these formats do not carry a
        server address.
        """
        session_string = session_string.strip()
        decoded = base64.urlsafe_b64decode(
            session_string + "=" * (-len(session_string) % 4)
        )

        if len(session_string) == self.SESSION_STRING_SIZE:
            dc_id, test_mode, auth_key, user_id, is_bot = struct.unpack(
                self.OLD_SESSION_STRING_FORMAT, decoded
            )
            api_id = None
        elif len(session_string) == self.SESSION_STRING_SIZE_64:
            dc_id, test_mode, auth_key, user_id, is_bot = struct.unpack(
                self.OLD_SESSION_STRING_FORMAT_64, decoded
            )
            api_id = None
        else:
            dc_id, api_id, test_mode, auth_key, user_id, is_bot = struct.unpack(
                self.SESSION_STRING_FORMAT, decoded
            )

        await self.dc_id(dc_id)
        if api_id is not None:
            await self.api_id(api_id)
        await self.test_mode(test_mode)
        await self.auth_key(auth_key)
        await self.user_id(user_id)
        await self.is_bot(is_bot)
        await self.date(0)

    async def export_session_string(self) -> str:
        """Exports the session string for the current session.

        Returns:
            ``str``: The session string for the current session.

        """
        packed = struct.pack(
            self.SESSION_STRING_FORMAT,
            await self.dc_id(),
            await self.api_id(),
            await self.test_mode(),
            await self.auth_key(),
            await self.user_id(),
            await self.is_bot(),
        )

        return base64.urlsafe_b64encode(packed).decode().rstrip("=")
