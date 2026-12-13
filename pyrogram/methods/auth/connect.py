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

from typing import TYPE_CHECKING

from pyrogram.session import Session
from pyrogram.session.internals import DataCenter

if TYPE_CHECKING:
    import pyrogram


class Connect:
    async def connect(
        self: "pyrogram.Client",
    ) -> bool:
        """Connect the client to Telegram servers.

        Returns:
            ``bool``: On success, in case the passed-in session is authorized, True is returned. Otherwise, in case
            the session needs to be authorized, False is returned.

        Raises:
            ConnectionError: In case you try to connect an already connected client.

        """
        if self.is_connected:
            msg = "Client is already connected"
            raise ConnectionError(msg)

        await self.load_session()

        dc_id = await self.storage.dc_id()
        test_mode = await self.storage.test_mode()
        server_address = None
        port = None

        # Older/custom storage engines may not persist endpoints. When they
        # do, pin reconnects to the endpoint recorded for this session; fill
        # missing values once from the static DC table for migrated sessions.
        if callable(getattr(self.storage, "server_address", None)):
            server_address = await self.storage.server_address()
        if callable(getattr(self.storage, "port", None)):
            port = await self.storage.port()

        if server_address is None or port is None:
            server_address, port = DataCenter(dc_id, test_mode, self.ipv6, False)
            if callable(getattr(self.storage, "server_address", None)):
                await self.storage.server_address(server_address)
            if callable(getattr(self.storage, "port", None)):
                await self.storage.port(port)

        self.session = Session(
            self,
            dc_id,
            await self.storage.auth_key(),
            test_mode,
            server_address=server_address,
            port=port,
        )

        await self.session.start()

        self.is_connected = True

        return bool(await self.storage.user_id())
