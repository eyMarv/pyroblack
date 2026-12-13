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


from .add_checklist_tasks import AddChecklistTasks
from .add_paid_message_reaction import AddPaidMessageReaction
from .add_poll_option import AddPollOption
from .add_to_gifs import AddToGifs
from .approve_suggested_post import ApproveSuggestedPost
from .compose_text_with_ai import ComposeTextWithAI
from .copy_media_group import CopyMediaGroup
from .copy_message import CopyMessage
from .count_public_messages_by_tag import CountPublicMessagesByTag
from .decline_suggested_post import DeclineSuggestedPost
from .delete_chat_history import DeleteChatHistory
from .delete_direct_messages_chat_topic_history import (
    DeleteDirectMessagesChatTopicHistory,
)
from .delete_messages import DeleteMessages
from .delete_poll_option import DeletePollOption
from .delete_scheduled_messages import DeleteScheduledMessages
from .download_media import DownloadMedia
from .edit_cached_media import EditCachedMedia
from .edit_inline_caption import EditInlineCaption
from .edit_inline_media import EditInlineMedia
from .edit_inline_reply_markup import EditInlineReplyMarkup
from .edit_inline_text import EditInlineText
from .edit_message_caption import EditMessageCaption
from .edit_message_checklist import EditMessageChecklist
from .edit_message_media import EditMessageMedia
from .edit_message_reply_markup import EditMessageReplyMarkup
from .edit_message_text import EditMessageText
from .fix_text_with_ai import FixTextWithAI
from .forward_media_group import ForwardMediaGroup
from .forward_messages import ForwardMessages
from .get_available_effects import GetAvailableEffects
from .get_chat_history import GetChatHistory
from .get_chat_history_count import GetChatHistoryCount
from .get_chat_sponsored_messages import GetChatSponsoredMessages
from .get_custom_emoji_stickers import GetCustomEmojiStickers
from .get_direct_messages_chat_topic_history import GetDirectMessagesChatTopicHistory
from .get_discussion_message import GetDiscussionMessage
from .get_discussion_replies import GetDiscussionReplies
from .get_discussion_replies_count import GetDiscussionRepliesCount
from .get_main_web_app import GetMainWebApp
from .get_media_group import GetMediaGroup
from .get_message_read_participants import GetMessageReadParticipants
from .get_poll_results import GetPollResults
from .get_poll_stats import GetPollStats
from .get_messages import GetMessages
from .get_scheduled_messages import GetScheduledMessages
from .get_user_personal_chat_messages import GetUserPersonalChatMessages
from .get_user_personal_chat_messages_count import GetUserPersonalChatMessagesCount
from .get_web_app_link_url import GetWebAppLinkUrl
from .get_web_app_url import GetWebAppUrl
from .mark_checklist_tasks_as_done import MarkChecklistTasksAsDone
from .open_web_app import OpenWebApp
from .read_chat_history import ReadChatHistory
from .read_mentions import ReadMentions
from .read_reactions import ReadReactions
from .retract_vote import RetractVote
from .search_global import SearchGlobal
from .search_global_count import SearchGlobalCount
from .search_global_hashtag_messages import SearchGlobalHashtagMessages
from .search_global_hashtag_messages_count import SearchGlobalHashtagMessagesCount
from .search_messages import SearchMessages
from .search_messages_count import SearchMessagesCount
from .search_posts import SearchPosts
from .search_posts_count import SearchPostsCount
from .search_public_messages_by_tag import SearchPublicMessagesByTag
from .send_animation import SendAnimation
from .send_audio import SendAudio
from .send_cached_media import SendCachedMedia
from .send_chat_action import SendChatAction
from .send_checklist import SendChecklist
from .send_contact import SendContact
from .send_dice import SendDice
from .send_document import SendDocument
from .send_invoice import SendInvoice
from .send_live_photo import SendLivePhoto
from .send_location import SendLocation
from .send_media_group import SendMediaGroup
from .send_message import SendMessage
from .send_paid_media import SendPaidMedia
from .send_photo import SendPhoto
from .send_poll import SendPoll
from .send_reaction import SendReaction
from .send_rich_message import SendRichMessage
from .send_rich_message_draft import SendRichMessageDraft
from .send_scheduled_messages import SendScheduledMessages
from .send_screenshot_notification import SendScreenshotNotification
from .send_sticker import SendSticker
from .send_venue import SendVenue
from .send_video import SendVideo
from .send_video_note import SendVideoNote
from .send_voice import SendVoice
from .send_web_page import SendWebPage
from .set_direct_messages_chat_topic_is_marked_as_unread import (
    SetDirectMessagesChatTopicIsMarkedAsUnread,
)
from .set_reaction import SetReaction
from .start_bot import StartBot
from .stop_poll import StopPoll
from .stream_media import StreamMedia
from .summarize_message import SummarizeMessage
from .transcribe_audio import TranscribeAudio
from .translate_text import TranslateText
from .view_messages import ViewMessages
from .vote_poll import VotePoll

from .get_rich_message import GetRichMessage
from .send_message_draft import SendMessageDraft
from .summarize_text import SummarizeText
from .edit_message_widget_data import EditMessageWidgetData
from .edit_shared_widget_data import EditSharedWidgetData
from .send_shared_widget import SendSharedWidget
from .send_widget import SendWidget

class Messages(
    GetRichMessage,
    SendMessageDraft,
    SummarizeText,
    EditMessageWidgetData,
    EditSharedWidgetData,
    SendSharedWidget,
    SendWidget,
    AddChecklistTasks,
    CopyMediaGroup,
    CopyMessage,
    DeleteChatHistory,
    DeleteMessages,
    DownloadMedia,
    EditCachedMedia,
    EditInlineCaption,
    EditInlineMedia,
    EditInlineReplyMarkup,
    EditInlineText,
    EditMessageCaption,
    EditMessageMedia,
    EditMessageReplyMarkup,
    EditMessageText,
    ForwardMediaGroup,
    ForwardMessages,
    GetAvailableEffects,
    GetChatHistory,
    GetChatHistoryCount,
    GetCustomEmojiStickers,
    GetDiscussionMessage,
    GetDiscussionReplies,
    GetDiscussionRepliesCount,
    GetMediaGroup,
    GetMessageReadParticipants,
    GetMessages,
    GetPollResults,
    GetPollStats,
    GetScheduledMessages,
    ReadChatHistory,
    RetractVote,
    SearchGlobal,
    SearchGlobalCount,
    SearchGlobalHashtagMessages,
    SearchGlobalHashtagMessagesCount,
    SearchMessages,
    SearchMessagesCount,
    SearchPosts,
    SearchPostsCount,
    SendAnimation,
    SendAudio,
    SendCachedMedia,
    SendChatAction,
    SendContact,
    SendDice,
    SendDocument,
    SendInvoice,
    SendLocation,
    SendMediaGroup,
    SendMessage,
    SendPaidMedia,
    SendPhoto,
    SendPoll,
    AddPaidMessageReaction,
    SendReaction,
    SetReaction,
    SendSticker,
    SendVenue,
    SendVideo,
    SendVideoNote,
    SendVoice,
    SendWebPage,
    StartBot,
    StopPoll,
    StreamMedia,
    TranscribeAudio,
    ViewMessages,
    VotePoll,
    GetChatSponsoredMessages,
    SearchPublicMessagesByTag,
    CountPublicMessagesByTag,
    TranslateText,
    SendScreenshotNotification,
    SendChecklist,
    EditMessageChecklist,
    MarkChecklistTasksAsDone,
    AddPollOption,
    DeletePollOption,
    DeleteScheduledMessages,
    ApproveSuggestedPost,
    DeclineSuggestedPost,
    AddToGifs,
    ReadMentions,
    ReadReactions,
    SummarizeMessage,
    ComposeTextWithAI,
    FixTextWithAI,
    GetMainWebApp,
    GetWebAppUrl,
    GetWebAppLinkUrl,
    OpenWebApp,
    GetDirectMessagesChatTopicHistory,
    DeleteDirectMessagesChatTopicHistory,
    SetDirectMessagesChatTopicIsMarkedAsUnread,
    GetUserPersonalChatMessages,
    GetUserPersonalChatMessagesCount,
    SendLivePhoto,
    SendRichMessage,
    SendRichMessageDraft,
    SendScheduledMessages,
):
    pass


# pyroblack <= 2.7.6 defined ``GetStickers`` in this package, before it moved to
# ``methods.stickers``. Re-exported so ``from pyrogram.methods.messages import
# GetStickers`` still resolves. Imported at the bottom to keep the ``Messages``
# MRO above unchanged.
from pyrogram.methods.stickers import GetStickers as GetStickers  # noqa: E402
