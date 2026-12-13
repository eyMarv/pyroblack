from .delete_all_welcome_messages import DeleteAllWelcomeMessages
from .delete_ephemeral_message import DeleteEphemeralMessage
from .delete_welcome_message import DeleteWelcomeMessage
from .edit_ephemeral_message_caption import EditEphemeralMessageCaption
from .edit_ephemeral_message_media import EditEphemeralMessageMedia
from .edit_ephemeral_message_reply_markup import EditEphemeralMessageReplyMarkup
from .edit_ephemeral_message_text import EditEphemeralMessageText
from .get_ephemeral_callback_answer import GetEphemeralCallbackAnswer
from .get_welcome_messages import GetWelcomeMessages
from .report_ephemeral_message import ReportEphemeralMessage
from .send_ephemeral_message import SendEphemeralMessage


class Ephemeral(
    SendEphemeralMessage,
    DeleteEphemeralMessage,
    EditEphemeralMessageText,
    EditEphemeralMessageCaption,
    EditEphemeralMessageMedia,
    EditEphemeralMessageReplyMarkup,
    ReportEphemeralMessage,
    GetEphemeralCallbackAnswer,
    GetWelcomeMessages,
    DeleteWelcomeMessage,
    DeleteAllWelcomeMessages,
):
    pass
