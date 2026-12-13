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

from .tcp import TCP, Proxy, proxy_type_by_scheme
from .tcp_abridged import TCPAbridged
from .tcp_abridged_o import TCPAbridgedO
from .tcp_full import TCPFull
from .tcp_intermediate import TCPIntermediate
from .tcp_intermediate_o import TCPIntermediateO
from .tcp_mtproxy_abridged import TCPMTProxyAbridged
from .tcp_mtproxy_padded_intermediate import TCPMTProxyPaddedIntermediate

# ``Proxy``/``proxy_type_by_scheme`` restored from pyroblack <= 2.7.6.
__all__ = [
    "TCP",
    "Proxy",
    "TCPAbridged",
    "TCPAbridgedO",
    "TCPFull",
    "TCPIntermediate",
    "TCPIntermediateO",
    "TCPMTProxyAbridged",
    "TCPMTProxyPaddedIntermediate",
    "proxy_type_by_scheme",
]
