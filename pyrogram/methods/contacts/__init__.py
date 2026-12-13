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


from .add_contact import AddContact
from .delete_contacts import DeleteContacts
from .import_no_paid_messages_token import ImportNoPaidMessagesToken
from .export_no_paid_messages_token import ExportNoPaidMessagesToken
from .get_blocked_message_senders import GetBlockedMessageSenders
from .get_contacts import GetContacts
from .get_contacts_count import GetContactsCount
from .import_contacts import ImportContacts
from .search_contacts import SearchContacts
from .set_contact_note import SetContactNote


class Contacts(
    AddContact,
    DeleteContacts,
    ImportNoPaidMessagesToken,
    ExportNoPaidMessagesToken,
    GetContacts,
    GetContactsCount,
    ImportContacts,
    SearchContacts,
    SetContactNote,
    GetBlockedMessageSenders,
):
    pass
