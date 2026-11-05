import logging

import telebot

from storage import Storage

log = logging.getLogger(__name__)

ACTIVE_STATUSES = {"member", "administrator", "creator"}


class TelegramClient:
    def __init__(self, token: str, storage: Storage, bot: telebot.TeleBot | None = None):
        self.bot = bot or telebot.TeleBot(token)
        self.storage = storage

    def collect_chats(self) -> None:
        """Record chats from pending updates (bot added to a group, /start)."""
        updates = self.bot.get_updates(allowed_updates=["message", "my_chat_member"])
        for update in updates:
            change = update.my_chat_member
            if change and change.new_chat_member.status in ACTIVE_STATUSES:
                self.storage.add_chat(change.chat.id)
            message = update.message
            if message and (message.text or "").startswith("/start"):
                self.storage.add_chat(message.chat.id)
        if updates:
            # Acknowledge: Telegram drops updates with id < offset.
            self.bot.get_updates(offset=updates[-1].update_id + 1, limit=1)

    def send_to_all(self, text: str) -> None:
        for chat_id in self.storage.list_chats():
            try:
                self.bot.send_message(chat_id, text)
            except Exception:
                log.exception("Could not send message to chat %s", chat_id)
