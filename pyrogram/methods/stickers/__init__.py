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

from .add_sticker_to_set import AddStickerToSet
from .add_favorite_sticker import AddFavoriteSticker
from .add_recent_sticker import AddRecentSticker
from .change_sticker_set import ChangeStickerSet
from .clear_recent_stickers import ClearRecentStickers
from .create_new_sticker_set import CreateNewStickerSet
from .delete_sticker_from_set import DeleteStickerFromSet
from .delete_sticker_set import DeleteStickerSet
from .get_favorite_stickers import GetFavoriteStickers
from .get_owned_sticker_sets import GetOwnedStickerSets
from .get_recent_stickers import GetRecentStickers
from .get_suggested_sticker_set_name import GetSuggestedStickerSetName
from .remove_favorite_sticker import RemoveFavoriteSticker
from .remove_recent_sticker import RemoveRecentSticker
from .reorder_installed_sticker_sets import ReorderInstalledStickerSets
from .replace_sticker_in_set import ReplaceStickerInSet
from .search_sticker_sets import SearchStickerSets
from .search_stickers import SearchStickers
from .set_custom_emoji_sticker_set_thumbnail import SetCustomEmojiStickerSetThumbnail
from .set_sticker_emoji_list import SetStickerEmojiList
from .set_sticker_keywords import SetStickerKeywords
from .set_sticker_mask_position import SetStickerMaskPosition
from .set_sticker_position_in_set import SetStickerPositionInSet
from .set_sticker_set_thumbnail import SetStickerSetThumbnail
from .set_sticker_set_title import SetStickerSetTitle
from .upload_sticker_file import UploadStickerFile
from .create_sticker_set import CreateStickerSet
from .get_message_effects import GetMessageEffects
from .get_sticker_set import GetStickerSet
from .get_stickers import GetStickers


class Stickers(
    AddStickerToSet,
    CreateStickerSet,
    GetMessageEffects,
    GetStickerSet,
    AddFavoriteSticker,
    AddRecentSticker,
    ChangeStickerSet,
    ClearRecentStickers,
    CreateNewStickerSet,
    DeleteStickerFromSet,
    DeleteStickerSet,
    GetFavoriteStickers,
    GetOwnedStickerSets,
    GetRecentStickers,
    GetSuggestedStickerSetName,
    RemoveFavoriteSticker,
    RemoveRecentSticker,
    ReorderInstalledStickerSets,
    ReplaceStickerInSet,
    SearchStickerSets,
    SearchStickers,
    SetCustomEmojiStickerSetThumbnail,
    SetStickerEmojiList,
    SetStickerKeywords,
    SetStickerMaskPosition,
    SetStickerPositionInSet,
    SetStickerSetThumbnail,
    SetStickerSetTitle,
    UploadStickerFile,
    GetStickers,
):
    pass
