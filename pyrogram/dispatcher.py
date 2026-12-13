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
import inspect
import logging
from collections import OrderedDict
from contextlib import asynccontextmanager

import pyrogram
from pyrogram import utils
from pyrogram.handlers import (
    BotBusinessConnectHandler,
    BotBusinessMessageHandler,
    BusinessBotConnectionHandler,
    CallbackQueryHandler,
    ChatBoostHandler,
    ChatJoinRequestHandler,
    ChatMemberUpdatedHandler,
    ChosenInlineResultHandler,
    ConversationHandler,
    DeletedBotBusinessMessagesHandler,
    DeletedMessagesHandler,
    EditedBotBusinessMessageHandler,
    EditedMessageHandler,
    ErrorHandler,
    GuestMessageHandler,
    InlineQueryHandler,
    ManagedBotUpdateHandler,
    MessageHandler,
    MessageReactionCountUpdatedHandler,
    MessageReactionUpdatedHandler,
    PollHandler,
    PreCheckoutQueryHandler,
    PurchasedPaidMediaHandler,
    RawUpdateHandler,
    ShippingQueryHandler,
    SharedWidgetQueryHandler,
    StoryHandler,
    TonWalletStateHandler,
    WidgetQueryHandler,
    UserStatusHandler,
)
from pyrogram.raw.types import (
    UpdateBotBusinessConnect,
    UpdateBotCallbackQuery,
    UpdateBotChatBoost,
    UpdateBotChatInviteRequester,
    UpdateBotDeleteBusinessMessage,
    UpdateBotEditBusinessMessage,
    UpdateBotGuestChatQuery,
    UpdateBotInlineQuery,
    UpdateBotInlineSend,
    UpdateBotMessageReaction,
    UpdateBotMessageReactions,
    UpdateBotNewBusinessMessage,
    UpdateBotPrecheckoutQuery,
    UpdateBotPurchasedPaidMedia,
    UpdateBotShippingQuery,
    UpdateBotStopped,
    UpdateBotWidgetCopyQuery,
    UpdateBotWidgetQuery,
    UpdateBusinessBotCallbackQuery,
    UpdateChannelParticipant,
    UpdateChatParticipant,
    UpdateDeleteChannelMessages,
    UpdateDeleteMessages,
    UpdateEditChannelMessage,
    UpdateEditEphemeralMessage,
    UpdateEditMessage,
    UpdateInlineBotCallbackQuery,
    UpdateInlineBotWidgetQuery,
    UpdateManagedBot,
    UpdateMessagePoll,
    UpdateMessagePollVote,
    UpdateDeleteEphemeralMessages,
    UpdateNewChannelMessage,
    UpdateNewEphemeralMessage,
    UpdateNewMessage,
    UpdateNewScheduledMessage,
    UpdateStory,
    UpdateUserStatus,
    UpdateWalletState,
)

log = logging.getLogger(__name__)


class Dispatcher:
    UPDATE_QUEUE_SIZE = 256
    ENQUEUE_TIMEOUT = 5

    NEW_MESSAGE_UPDATES = (
        UpdateNewMessage,
        UpdateNewChannelMessage,
        UpdateNewScheduledMessage,
        UpdateBotNewBusinessMessage,
        UpdateNewEphemeralMessage,
    )
    EDIT_MESSAGE_UPDATES = (
        UpdateEditMessage,
        UpdateEditChannelMessage,
        UpdateBotEditBusinessMessage,
        UpdateEditEphemeralMessage,
    )
    DELETE_MESSAGES_UPDATES = (
        UpdateDeleteMessages,
        UpdateDeleteChannelMessages,
        UpdateBotDeleteBusinessMessage,
        UpdateDeleteEphemeralMessages,
    )
    CALLBACK_QUERY_UPDATES = (
        UpdateBotCallbackQuery,
        UpdateInlineBotCallbackQuery,
        UpdateBusinessBotCallbackQuery,
    )
    CHAT_MEMBER_UPDATES = (
        UpdateChatParticipant,
        UpdateChannelParticipant,
        UpdateBotStopped,
    )
    USER_STATUS_UPDATES = (UpdateUserStatus,)
    BOT_INLINE_QUERY_UPDATES = (UpdateBotInlineQuery,)
    POLL_UPDATES = (UpdateMessagePoll,)
    POLL_ANSWER_UPDATES = (UpdateMessagePollVote,)
    CHOSEN_INLINE_RESULT_UPDATES = (UpdateBotInlineSend,)
    CHAT_JOIN_REQUEST_UPDATES = (UpdateBotChatInviteRequester,)
    MESSAGE_BOT_NA_REACTION_UPDATES = (UpdateBotMessageReaction,)
    MESSAGE_BOT_A_REACTION_UPDATES = (UpdateBotMessageReactions,)
    PRE_CHECKOUT_QUERY_UPDATES = (UpdateBotPrecheckoutQuery,)
    SHIPPING_QUERY_UPDATES = (UpdateBotShippingQuery,)
    NEW_STORY_UPDATES = (UpdateStory,)
    BOT_BUSINESS_CONNECT_UPDATES = (UpdateBotBusinessConnect,)
    PURCHASED_PAID_MEDIA_UPDATES = (UpdateBotPurchasedPaidMedia,)
    MANAGED_BOT_UPDATES = (UpdateManagedBot,)
    CHAT_BOOST_UPDATES = (UpdateBotChatBoost,)
    GUEST_MESSAGE_UPDATES = (UpdateBotGuestChatQuery,)
    TON_WALLET_STATE_UPDATES = (UpdateWalletState,)
    WIDGET_QUERY_UPDATES = (UpdateBotWidgetQuery, UpdateInlineBotWidgetQuery)
    SHARED_WIDGET_QUERY_UPDATES = (UpdateBotWidgetCopyQuery,)

    # pyroblack <= 2.7.6 routed business updates through their own groups and
    # handler classes. The rebase folded them into the regular message groups
    # above (a business message is a Message), but the names are still read by
    # applications and the dedicated handlers must keep firing, so the message
    # parsers below report both handler types for a business update.
    NEW_BOT_BUSINESS_MESSAGE_UPDATES = (UpdateBotNewBusinessMessage,)
    EDIT_BOT_BUSINESS_MESSAGE_UPDATES = (UpdateBotEditBusinessMessage,)
    DELETE_BOT_BUSINESS_MESSAGES_UPDATES = (UpdateBotDeleteBusinessMessage,)

    def __init__(self, client: "pyrogram.Client") -> None:
        self.client = client

        self.handler_worker_tasks = []
        self.locks_list = []

        self.updates_queue = asyncio.Queue(maxsize=self.UPDATE_QUEUE_SIZE)
        self.enqueued_updates = 0
        self.dropped_updates = 0
        self.groups = OrderedDict()
        self.starting = False
        self.unread_warned = False

        self.conversation_handler = ConversationHandler()
        self.groups[0] = [self.conversation_handler]

        async def message_parser(update, users, chats):
            business_connection_id = getattr(update, "connection_id", None)
            return (
                await pyrogram.types.Message._parse(
                    self.client,
                    update.message,
                    users,
                    chats,
                    is_scheduled=isinstance(update, UpdateNewScheduledMessage),
                    business_connection_id=business_connection_id,
                    raw_reply_to_message=getattr(update, "reply_to_message", None),
                    replies=0 if business_connection_id else self.client.fetch_replies,
                ),
                MessageHandler
                if business_connection_id is None
                else (MessageHandler, BotBusinessMessageHandler),
            )

        async def edited_message_parser(update, users, chats):
            # Edited messages are parsed the same way as new messages, but the handler is different
            parsed, _ = await message_parser(update, users, chats)

            return (
                parsed,
                EditedMessageHandler
                if getattr(update, "connection_id", None) is None
                else (EditedMessageHandler, EditedBotBusinessMessageHandler),
            )

        async def deleted_messages_parser(update, users, chats):
            return (
                await utils.parse_deleted_messages(self.client, update, users, chats),
                DeletedMessagesHandler
                if getattr(update, "connection_id", None) is None
                else (DeletedMessagesHandler, DeletedBotBusinessMessagesHandler),
            )

        async def callback_query_parser(update, users, chats):
            return (
                await pyrogram.types.CallbackQuery._parse(
                    self.client, update, users, chats
                ),
                CallbackQueryHandler,
            )

        async def user_status_parser(update, users, chats):
            return (
                pyrogram.types.User._parse_user_status(self.client, update),
                UserStatusHandler,
            )

        async def inline_query_parser(update, users, chats):
            return (
                pyrogram.types.InlineQuery._parse(self.client, update, users),
                InlineQueryHandler,
            )

        async def poll_parser(update, users, chats):
            return (
                await pyrogram.types.Poll._parse_update(
                    self.client,
                    update,
                    users,
                    chats,
                ),
                PollHandler,
            )

        async def poll_answer_parser(update, users, chats):
            return (
                pyrogram.types.PollAnswer._parse_update(
                    self.client,
                    update,
                    users,
                    chats,
                ),
                PollHandler,
            )

        async def chosen_inline_result_parser(update, users, chats):
            return (
                pyrogram.types.ChosenInlineResult._parse(self.client, update, users),
                ChosenInlineResultHandler,
            )

        async def chat_member_updated_parser(update, users, chats):
            return (
                pyrogram.types.ChatMemberUpdated._parse(
                    self.client, update, users, chats
                ),
                ChatMemberUpdatedHandler,
            )

        async def chat_join_request_parser(update, users, chats):
            return (
                pyrogram.types.ChatJoinRequest._parse(
                    self.client, update, users, chats
                ),
                ChatJoinRequestHandler,
            )

        async def message_bot_na_reaction_parser(update, users, chats):
            return (
                pyrogram.types.MessageReactionUpdated._parse(
                    self.client, update, users, chats
                ),
                MessageReactionUpdatedHandler,
            )

        async def message_bot_a_reaction_parser(update, users, chats):
            return (
                pyrogram.types.MessageReactionCountUpdated._parse(
                    self.client, update, users, chats
                ),
                MessageReactionCountUpdatedHandler,
            )

        async def shipping_query_parser(update, users, chats):
            return (
                await pyrogram.types.ShippingQuery._parse(self.client, update, users),
                ShippingQueryHandler,
            )

        async def pre_checkout_query_parser(update, users, chats):
            return (
                await pyrogram.types.PreCheckoutQuery._parse(
                    self.client, update, users
                ),
                PreCheckoutQueryHandler,
            )

        async def story_parser(update, users, chats):
            return (
                await pyrogram.types.Story._parse(
                    self.client,
                    users,
                    chats,
                    None,
                    None,
                    update,
                    None,
                    None,
                ),
                StoryHandler,
            )

        async def bot_business_connect_parser(update, users, chats):
            return (
                pyrogram.types.BusinessConnection._parse(
                    self.client, update, users, chats
                ),
                # pyroblack <= 2.7.6 dispatched this to BotBusinessConnectHandler;
                # keep both so old and new registrations both fire.
                (BusinessBotConnectionHandler, BotBusinessConnectHandler),
            )

        async def purchased_paid_media_parser(update, users, chats):
            return (
                pyrogram.types.PaidMediaPurchased._parse(self.client, update, users),
                PurchasedPaidMediaHandler,
            )

        async def managed_bot_update_parser(update, users, chats):
            return (
                pyrogram.types.ManagedBotUpdated._parse(self.client, update, users),
                ManagedBotUpdateHandler,
            )

        async def chat_boost_parser(update, users, chats):
            return (
                pyrogram.types.ChatBoostUpdated._parse(
                    self.client, update, users, chats
                ),
                ChatBoostHandler,
            )

        async def guest_message_parser(update, users, chats):
            for ref in getattr(update, "reference_messages", None) or []:
                await pyrogram.types.Message._parse(self.client, ref, users, chats)
            parsed, _ = await message_parser(update, users, chats)
            return (
                parsed,
                GuestMessageHandler,
            )


        async def ton_wallet_state_parser(update, users, chats):
            return (
                pyrogram.types.TonWalletState._parse(update.state),
                TonWalletStateHandler,
            )

        async def widget_query_parser(update, users, chats):
            return (
                await pyrogram.types.WidgetQuery._parse(
                    self.client, update, users, chats
                ),
                WidgetQueryHandler,
            )

        async def shared_widget_query_parser(update, users, chats):
            return (
                await pyrogram.types.SharedWidgetQuery._parse(
                    self.client, update, users, chats
                ),
                SharedWidgetQueryHandler,
            )

        self.update_parsers = {
            Dispatcher.NEW_MESSAGE_UPDATES: message_parser,
            Dispatcher.EDIT_MESSAGE_UPDATES: edited_message_parser,
            Dispatcher.DELETE_MESSAGES_UPDATES: deleted_messages_parser,
            Dispatcher.CALLBACK_QUERY_UPDATES: callback_query_parser,
            Dispatcher.USER_STATUS_UPDATES: user_status_parser,
            Dispatcher.BOT_INLINE_QUERY_UPDATES: inline_query_parser,
            Dispatcher.POLL_UPDATES: poll_parser,
            Dispatcher.POLL_ANSWER_UPDATES: poll_answer_parser,
            Dispatcher.CHOSEN_INLINE_RESULT_UPDATES: chosen_inline_result_parser,
            Dispatcher.CHAT_MEMBER_UPDATES: chat_member_updated_parser,
            Dispatcher.CHAT_JOIN_REQUEST_UPDATES: chat_join_request_parser,
            Dispatcher.MESSAGE_BOT_NA_REACTION_UPDATES: message_bot_na_reaction_parser,
            Dispatcher.MESSAGE_BOT_A_REACTION_UPDATES: message_bot_a_reaction_parser,
            Dispatcher.SHIPPING_QUERY_UPDATES: shipping_query_parser,
            Dispatcher.PRE_CHECKOUT_QUERY_UPDATES: pre_checkout_query_parser,
            Dispatcher.NEW_STORY_UPDATES: story_parser,
            Dispatcher.BOT_BUSINESS_CONNECT_UPDATES: bot_business_connect_parser,
            Dispatcher.PURCHASED_PAID_MEDIA_UPDATES: purchased_paid_media_parser,
            Dispatcher.MANAGED_BOT_UPDATES: managed_bot_update_parser,
            Dispatcher.CHAT_BOOST_UPDATES: chat_boost_parser,
            Dispatcher.GUEST_MESSAGE_UPDATES: guest_message_parser,
            Dispatcher.TON_WALLET_STATE_UPDATES: ton_wallet_state_parser,
            Dispatcher.WIDGET_QUERY_UPDATES: widget_query_parser,
            Dispatcher.SHARED_WIDGET_QUERY_UPDATES: shared_widget_query_parser,
        }

        self.update_parsers = {
            key: value
            for key_tuple, value in self.update_parsers.items()
            for key in key_tuple
        }

    @property
    def stats(self) -> dict:
        return {
            "queued_updates": self.updates_queue.qsize(),
            "enqueued_updates": self.enqueued_updates,
            "dropped_updates": self.dropped_updates,
            "update_queue_capacity": self.updates_queue.maxsize,
            "handler_workers": len(self.handler_worker_tasks),
        }

    async def enqueue_update(self, update, users=None, chats=None) -> bool:
        """Enqueue one parsed-update tuple with an explicit overload policy."""
        if users is None and chats is None and isinstance(update, tuple):
            update, users, chats = update

        try:
            self.updates_queue.put_nowait((update, users, chats))
            self.enqueued_updates += 1
            return True
        except asyncio.QueueFull:
            pass

        if not self.handler_worker_tasks and not self.starting:
            if not self.unread_warned:
                self.unread_warned = True
                log.warning(
                    "Dropping updates: no handler worker is running to read them. "
                    "Start the client or pass no_updates=True."
                )
            self.dropped_updates += 1
            return False

        try:
            await asyncio.wait_for(
                self.updates_queue.put((update, users, chats)),
                self.ENQUEUE_TIMEOUT,
            )
        except asyncio.TimeoutError:
            log.warning(
                "Dropping %s update after %ss: handlers cannot keep up "
                "(queue size %s)",
                type(update).__name__,
                self.ENQUEUE_TIMEOUT,
                self.updates_queue.maxsize,
            )
            self.dropped_updates += 1
            return False
        self.enqueued_updates += 1
        return True

    async def start(self) -> None:
        self.starting = True
        self.unread_warned = False

        try:
            if callable(self.client.start_handler):
                try:
                    await self.client.start_handler(self.client)
                except Exception as e:
                    log.exception(e)

            if not self.client.no_updates:
                for _i in range(self.client.workers):
                    self.locks_list.append(asyncio.Lock())

                    self.handler_worker_tasks.append(
                        self.client.loop.create_task(
                            self.handler_worker(self.locks_list[-1])
                        ),
                    )

                log.info("Started %s HandlerTasks", self.client.workers)

                if not self.client.skip_updates:
                    await self.client.recover_gaps()
        finally:
            self.starting = False

    async def stop(self, clear_handlers: bool = True) -> None:
        if callable(self.client.stop_handler):
            try:
                await self.client.stop_handler(self.client)
            except Exception as e:
                log.exception(e)

        if not self.client.no_updates:
            for _ in range(self.client.workers):
                try:
                    self.updates_queue.put_nowait(None)
                except asyncio.QueueFull:
                    try:
                        await asyncio.wait_for(
                            self.updates_queue.put(None), self.ENQUEUE_TIMEOUT
                        )
                    except asyncio.TimeoutError:
                        log.warning(
                            "Updates queue still full during stop; cancelling workers"
                        )
                        break

            for task in self.handler_worker_tasks:
                try:
                    await asyncio.wait_for(task, timeout=10)
                except asyncio.TimeoutError:
                    log.warning("Handler worker timed out during stop; cancelling")
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
                except Exception:
                    pass

            # Retire stale sentinels and drop parsed peer graphs left behind by
            # a cancelled worker so the next generation starts with a clean queue.
            while not self.updates_queue.empty():
                try:
                    self.updates_queue.get_nowait()
                    self.updates_queue.task_done()
                except asyncio.QueueEmpty:
                    break

            self.handler_worker_tasks.clear()
            self.locks_list.clear()
            if clear_handlers:
                self.groups.clear()

            log.info("Stopped %s HandlerTasks", self.client.workers)

    def add_handler(self, handler, group: int) -> None:
        def add_nowait() -> None:
            if group not in self.groups:
                self.groups[group] = []
                self.groups = OrderedDict(sorted(self.groups.items()))

            self.groups[group].append(handler)

        async def fn() -> None:
            acquired = []
            try:
                for lock in list(self.locks_list):
                    await lock.acquire()
                    acquired.append(lock)
                add_nowait()
            finally:
                for lock in acquired:
                    lock.release()

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            # Handlers are commonly registered before asyncio.run() creates the
            # application loop. Mutate synchronously rather than scheduling into
            # a constructor-time loop that may never run.
            add_nowait()
        else:
            utils.run_in_background(fn(), self.client.loop)

    def remove_handler(self, handler, group: int) -> None:
        def remove_nowait() -> None:
            if group not in self.groups:
                msg = f"Group {group} does not exist. Handler was not removed."
                raise ValueError(msg)

            self.groups[group].remove(handler)

        async def fn() -> None:
            acquired = []
            try:
                for lock in list(self.locks_list):
                    await lock.acquire()
                    acquired.append(lock)
                remove_nowait()
            finally:
                for lock in acquired:
                    lock.release()

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            remove_nowait()
        else:
            utils.run_in_background(fn(), self.client.loop)

    async def handler_worker(self, lock) -> None:
        while True:
            packet = await self.updates_queue.get()

            if packet is None:
                break

            try:
                update, users, chats = packet
                parser = self.update_parsers.get(type(update), None)

                parsed_update, handler_type = (
                    await parser(update, users, chats)
                    if parser is not None
                    else (None, type(None))
                )

                async with lock:
                    # ---- pyromod listener resolution ----
                    # Before dispatching to registered handlers, check if
                    # there is a waiting pyromod listener for this update.
                    consumed = False
                    if parsed_update is not None and self.client is not None:
                        try:
                            listener_type = None
                            identifier = None
                            if isinstance(parsed_update, pyrogram.types.Message):
                                listener_type = pyrogram.enums.ListenerTypes.MESSAGE
                                identifier = pyrogram.types.Identifier(
                                    chat_id=parsed_update.chat.id,
                                    message_id=parsed_update.id,
                                    from_user_id=getattr(
                                        getattr(parsed_update, "from_user", None),
                                        "id",
                                        None,
                                    ),
                                )
                            elif isinstance(
                                parsed_update, pyrogram.types.CallbackQuery
                            ):
                                listener_type = (
                                    pyrogram.enums.ListenerTypes.CALLBACK_QUERY
                                )
                                msg = parsed_update.message
                                identifier = pyrogram.types.Identifier(
                                    chat_id=msg.chat.id if msg else None,
                                    message_id=msg.id if msg else None,
                                    from_user_id=parsed_update.from_user.id,
                                    inline_message_id=parsed_update.inline_message_id,
                                )

                            if listener_type is not None and identifier is not None:
                                listener = self.client.get_listener_matching_with_data(
                                    identifier,
                                    listener_type,
                                )
                                if listener is not None:
                                    consumed = True
                                    if listener.future and not listener.future.done():
                                        listener.future.set_result(parsed_update)
                                    elif callable(listener.callback):
                                        if inspect.iscoroutinefunction(
                                            listener.callback
                                        ):
                                            await listener.callback(
                                                self.client, parsed_update
                                            )
                                        else:
                                            await self.client.loop.run_in_executor(
                                                self.client.executor,
                                                listener.callback,
                                                self.client,
                                                parsed_update,
                                            )
                        except Exception as e:
                            log.debug("Pyromod listener resolution error: %s", e)

                    # ---- standard handler dispatch ----
                    if not consumed:
                        for group in self.groups.values():
                            for handler in group:
                                if isinstance(handler, ErrorHandler):
                                    continue

                                args = None

                                if isinstance(handler, handler_type):
                                    try:
                                        if await handler.check(
                                            self.client, parsed_update
                                        ):
                                            args = (parsed_update,)
                                    except Exception as e:
                                        log.exception(e)
                                        continue

                                elif isinstance(handler, RawUpdateHandler):
                                    try:
                                        if await handler.check(self.client, update):
                                            args = (update, users, chats)
                                    except Exception as e:
                                        log.exception(e)
                                        continue

                                if args is None:
                                    continue

                                try:
                                    if inspect.iscoroutinefunction(handler.callback):
                                        await handler.callback(self.client, *args)
                                    else:
                                        await self.client.loop.run_in_executor(
                                            self.client.executor,
                                            handler.callback,
                                            self.client,
                                            *args,
                                        )
                                except pyrogram.StopPropagation:
                                    raise
                                except pyrogram.ContinuePropagation:
                                    continue
                                except Exception as e:
                                    await self.handle_update_handler_exception(
                                        e,
                                        handler,
                                        update,
                                        users,
                                        chats,
                                    )

                                break
            except pyrogram.StopPropagation:
                pass
            except Exception as e:
                log.exception(e)
            finally:
                self.updates_queue.task_done()

    async def handle_update_handler_exception(
        self,
        exc: Exception,
        update_handler,
        update,
        users,
        chats,
    ) -> None:
        handled = False
        try:
            for group in self.groups.values():
                for handler in group:
                    if not isinstance(handler, ErrorHandler):
                        continue
                    if not isinstance(exc, handler.exceptions):
                        continue
                    try:
                        if inspect.iscoroutinefunction(handler.callback):
                            await handler.callback(
                                self.client,
                                exc,
                                update_handler,
                                update,
                                users,
                                chats,
                            )
                        else:
                            await self.client.loop.run_in_executor(
                                self.client.executor,
                                handler.callback,
                                self.client,
                                exc,
                                update_handler,
                                update,
                                users,
                                chats,
                            )
                        handled = True
                    except pyrogram.StopPropagation:
                        raise
                    except pyrogram.ContinuePropagation:
                        handled = True
                        continue
                    except Exception as e:
                        log.exception(e)
        finally:
            if not handled:
                log.exception(exc)
