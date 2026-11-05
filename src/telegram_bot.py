import logging
from collections.abc import Sequence

import telebot

from storage import Storage

log = logging.getLogger(__name__)

ACTIVE_STATUSES = {"member", "administrator", "creator"}


class TelegramClient:
    def __init__(
        self, token: str, storage: Storage, bot: telebot.TeleBot | None = None
    ):
        self.bot = bot or telebot.TeleBot(token)
        self.storage = storage
        self.offset: int | None = None

    def collect_chats(self) -> list[int]:
        """Register chats from pending updates and return the newly added ones.

        Any message registers its chat; `my_chat_member` updates register the
        chat when the bot is added to a group and unregister it when removed.
        Reads all pending updates, then acknowledges them (the final empty
        call carries the offset), so they are not delivered again.
        """
        new_chats: list[int] = []

        def register(chat_id: int) -> None:
            if self.storage.add_chat(chat_id) and chat_id not in new_chats:
                new_chats.append(chat_id)

        while True:
            updates = self.bot.get_updates(
                offset=self.offset, allowed_updates=["message", "my_chat_member"]
            )
            if not updates:
                break
            for update in updates:
                self.offset = update.update_id + 1
                change = update.my_chat_member
                if change:
                    if change.new_chat_member.status in ACTIVE_STATUSES:
                        register(change.chat.id)
                    else:
                        self.storage.remove_chat(change.chat.id)
                        if change.chat.id in new_chats:
                            new_chats.remove(change.chat.id)
                message = update.message
                if message:
                    new_id = getattr(message, "migrate_to_chat_id", None)
                    if new_id:  # group upgraded to supergroup: the chat id changes
                        self.storage.remove_chat(message.chat.id)
                        register(new_id)
                    else:
                        register(message.chat.id)
        return new_chats

    def send(self, chat_id: int, text: str) -> None:
        try:
            self.bot.send_message(chat_id, text)
        except Exception:
            log.exception("Could not send message to chat %s", chat_id)

    def send_to_all(self, text: str, exclude: Sequence[int] = ()) -> None:
        for chat_id in self.storage.list_chats():
            if chat_id not in exclude:
                self.send(chat_id, text)
