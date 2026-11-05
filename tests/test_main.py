from datetime import datetime, timezone
from types import SimpleNamespace

from main import format_message, run_check
from models import FreeGame
from storage import JsonStorage
from telegram_bot import TelegramClient

GAME = FreeGame(
    id="abc",
    namespace="ns",
    title="Game",
    url="https://store.epicgames.com/en-US/p/game",
    original_price="$19.99",
    start=datetime(2026, 1, 1, 15, tzinfo=timezone.utc),
    end=datetime(2026, 1, 8, 15, tzinfo=timezone.utc),
)


class FakeBot:
    def __init__(self, updates=(), fail_for=()):
        self.updates = list(updates)
        self.fail_for = set(fail_for)
        self.sent = []
        self.offsets = []

    def get_updates(self, offset=None, limit=None, allowed_updates=None):
        self.offsets.append(offset)
        return [] if offset else self.updates

    def send_message(self, chat_id, text):
        if chat_id in self.fail_for:
            raise RuntimeError("kicked")
        self.sent.append((chat_id, text))


def member_update(uid, chat_id, status):
    return SimpleNamespace(
        update_id=uid,
        message=None,
        my_chat_member=SimpleNamespace(
            chat=SimpleNamespace(id=chat_id),
            new_chat_member=SimpleNamespace(status=status),
        ),
    )


def start_update(uid, chat_id):
    return SimpleNamespace(
        update_id=uid,
        my_chat_member=None,
        message=SimpleNamespace(text="/start", chat=SimpleNamespace(id=chat_id)),
    )


def test_format_message():
    assert format_message(GAME) == (
        "Game is FREE on Epic Games Store until 2026-01-08 15:00 UTC "
        "(was $19.99). https://store.epicgames.com/en-US/p/game"
    )


def test_collect_chats_and_acknowledge(tmp_path):
    bot = FakeBot([member_update(10, -1, "member"), member_update(11, -2, "kicked"), start_update(12, 7)])
    storage = JsonStorage(tmp_path)
    TelegramClient("t", storage, bot).collect_chats()
    assert storage.list_chats() == [-1, 7]
    assert bot.offsets[-1] == 13


def test_new_game_sent_once(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    bot = FakeBot()
    client = TelegramClient("t", storage, bot)
    run_check(storage, client, [GAME])
    run_check(storage, client, [GAME])
    assert len(bot.sent) == 1
    assert storage.has_game(GAME.id, GAME.start)


def test_failing_chat_does_not_stop_others(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    storage.add_chat(2)
    bot = FakeBot(fail_for=[1])
    TelegramClient("t", storage, bot).send_to_all("hi")
    assert bot.sent == [(2, "hi")]
