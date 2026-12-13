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


from .answer_callback_query import AnswerCallbackQuery
from .answer_chat_join_request_query import AnswerChatJoinRequestQuery
from .answer_guest_query import AnswerGuestQuery
from .answer_inline_query import AnswerInlineQuery
from .answer_web_app_query import AnswerWebAppQuery
from .check_bot_username import CheckBotUsername
from .create_bot import CreateBot
from .delete_bot_commands import DeleteBotCommands
from .edit_user_star_subscription import EditUserStarSubscription
from .get_bot_commands import GetBotCommands
from .get_bot_default_privileges import GetBotDefaultPrivileges
from .get_bot_info import GetBotInfo
from .get_bot_info_description import GetBotInfoDescription
from .get_bot_info_short_description import GetBotInfoShortDescription
from .get_bot_name import GetBotName
from .get_chat_menu_button import GetChatMenuButton
from .get_game_high_scores import GetGameHighScores
from .get_inline_bot_results import GetInlineBotResults
from .get_managed_bot_access_settings import GetManagedBotAccessSettings
from .get_managed_bot_token import GetManagedBotToken
from .get_owned_bots import GetOwnedBots
from .get_similar_bots import GetSimilarBots
from .replace_managed_bot_token import ReplaceManagedBotToken
from .request_callback_answer import RequestCallbackAnswer
from .send_chat_join_request_web_app import SendChatJoinRequestWebApp
from .send_game import SendGame
from .send_inline_bot_result import SendInlineBotResult
from .send_message_draft import SendMessageDraft
from .send_web_app_custom_request import SendWebAppCustomRequest
from .set_bot_commands import SetBotCommands
from .set_bot_default_privileges import SetBotDefaultPrivileges
from .set_bot_info import SetBotInfo
from .set_bot_info_description import SetBotInfoDescription
from .set_bot_info_short_description import SetBotInfoShortDescription
from .set_bot_name import SetBotName
from .set_chat_menu_button import SetChatMenuButton
from .set_game_score import SetGameScore
from .set_managed_bot_access_settings import SetManagedBotAccessSettings

from .answer_widget_query import AnswerWidgetQuery

class Bots(
    AnswerWidgetQuery,
    AnswerCallbackQuery,
    AnswerInlineQuery,
    AnswerWebAppQuery,
    DeleteBotCommands,
    GetBotCommands,
    GetBotDefaultPrivileges,
    GetBotInfo,
    GetBotInfoDescription,
    GetBotInfoShortDescription,
    GetBotName,
    GetChatMenuButton,
    GetGameHighScores,
    GetInlineBotResults,
    RequestCallbackAnswer,
    SendGame,
    SendMessageDraft,
    SendInlineBotResult,
    SendWebAppCustomRequest,
    SetBotCommands,
    SetBotDefaultPrivileges,
    SetBotInfo,
    SetBotInfoDescription,
    SetBotInfoShortDescription,
    SetBotName,
    SetChatMenuButton,
    SetGameScore,
    GetOwnedBots,
    GetSimilarBots,
    CreateBot,
    CheckBotUsername,
    EditUserStarSubscription,
    GetManagedBotToken,
    ReplaceManagedBotToken,
    GetManagedBotAccessSettings,
    SetManagedBotAccessSettings,
    AnswerGuestQuery,
    AnswerChatJoinRequestQuery,
    SendChatJoinRequestWebApp,
):
    pass


# pyroblack <= 2.7.6 defined these mixins in this package, before they moved to
# ``methods.business``. Re-exported so ``from pyrogram.methods.bots import
# AnswerPreCheckoutQuery`` still resolves for code that composes its own Client.
# Imported at the bottom to keep the ``Bots`` MRO above unchanged.
from pyrogram.methods.business import (  # noqa: E402
    AnswerPreCheckoutQuery as AnswerPreCheckoutQuery,
    GetCollectibleItemInfo as GetCollectibleItemInfo,
    RefundStarPayment as RefundStarPayment,
)
