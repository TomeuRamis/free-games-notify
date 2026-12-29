import logging
from collections.abc import Callable, Sequence
from typing import Any

import telebot
from telebot.apihelper import ApiTelegramException

from storage import Storage

log = logging.getLogger(__name__)

ACTIVE_STATUSES = {"member", "administrator", "creator"}

# The bot is public, so registrations are bounded: a run must reach every chat within
# the Lambda timeout (see infra/stack.py). Groups get at most half of the places
# because one person can create many; a private chat needs its own Telegram account.
MAX_CHATS = 500
MAX_GROUPS = MAX_CHATS // 2
# Updates read per run, in batches of 100, so a flood cannot keep a run busy forever.
MAX_UPDATE_BATCHES = 50


def is_group(chat_id: int) -> bool:
    """Return whether the id is a group's (negative) and not a private chat's."""
    return chat_id < 0


class TelegramError(Exception):
    """A Telegram request failed; the message never contains the bot token."""


class TelegramClient:
    def __init__(
        self, token: str, storage: Storage, bot: telebot.TeleBot | None = None
    ):
        self.bot = bot or telebot.TeleBot(token)
        self.storage = storage
        self.offset: int | None = None
        self._token = token

    def _call(self, method: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Call a bot method without letting the token escape in an exception.

        The token is part of every request URL, and network errors quote the URL.
        """
        try:
            return method(*args, **kwargs)
        except ApiTelegramException:  # Telegram's own answer: no URL in it
            raise
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
        if self._token:
            error = error.replace(self._token, "<token>")
        # Raised outside the `except` block so the original (which has the URL) is
        # not attached as `__context__` and printed in tracebacks.
        raise TelegramError(error)

    def collect_chats(self) -> list[int]:
        """Register chats from pending updates and return the newly added ones.

        Any message registers its chat; `my_chat_member` updates register the
        chat when the bot is added to a group and unregister it when removed.
        Reads all pending updates, then acknowledges them (the final empty
        call carries the offset), so they are not delivered again. After
        `MAX_UPDATE_BATCHES` the rest is left for the next run.

        New chats beyond `MAX_CHATS` / `MAX_GROUPS` are ignored (and logged);
        they can write again once there is room.

        Raises:
            TelegramError: Telegram is unreachable.
            ApiTelegramException: Telegram rejected the request (e.g. bad token).
        """
        new_chats: list[int] = []
        # Kept in memory so messages from known chats cost no storage writes.
        known = set(self.storage.list_chats())
        rejected: set[int] = set()

        def register(chat_id: int) -> None:
            if chat_id in known:
                return
            if len(known) >= MAX_CHATS or (
                is_group(chat_id) and sum(map(is_group, known)) >= MAX_GROUPS
            ):
                rejected.add(chat_id)
                return
            known.add(chat_id)
            if self.storage.add_chat(chat_id):
                new_chats.append(chat_id)

        def unregister(chat_id: int) -> None:
            if chat_id not in known:
                return
            known.remove(chat_id)
            self.storage.remove_chat(chat_id)
            if chat_id in new_chats:
                new_chats.remove(chat_id)

        for _ in range(MAX_UPDATE_BATCHES):
            updates = self._call(
                self.bot.get_updates,
                offset=self.offset,
                allowed_updates=["message", "my_chat_member"],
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
                        unregister(change.chat.id)
                message = update.message
                if message:
                    new_id = getattr(message, "migrate_to_chat_id", None)
                    if new_id:  # group upgraded to supergroup: the chat id changes
                        unregister(message.chat.id)
                        register(new_id)
                    else:
                        register(message.chat.id)
        if rejected:
            log.warning("Chat limit reached: ignored %d new chat(s)", len(rejected))
        return new_chats

    def send(self, chat_id: int, text: str) -> bool:
        """Send `text` to one chat; never raises.

        Errors are logged. On HTTP 403 (bot blocked, kicked or chat deleted)
        the chat is unregistered so it is not retried on every run.

        Returns:
            True if the message was delivered, False otherwise.
        """
        try:
            self._call(self.bot.send_message, chat_id, text)
            return True
        except ApiTelegramException as e:
            if e.error_code == 403:
                log.warning("Chat %s is unreachable (%s); removing it", chat_id, e)
                self.storage.remove_chat(chat_id)
            else:
                log.exception("Could not send message to chat %s", chat_id)
        except Exception:
            log.exception("Could not send message to chat %s", chat_id)
        return False

    def send_to_all(self, text: str, exclude: Sequence[int] = ()) -> int:
        """Send `text` to every registered chat except those in `exclude`.

        Private chats go first, so many groups cannot delay them.

        Returns:
            The number of chats that received the message.
        """
        return sum(
            self.send(chat_id, text)
            for chat_id in sorted(self.storage.list_chats(), key=is_group)
            if chat_id not in exclude
        )
