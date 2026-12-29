import traceback
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast

import pytest
import telebot
from telebot import apihelper
from telebot.apihelper import ApiTelegramException

import main as main_module
import telegram_bot
from config import ConfigError
from dynamo_storage import DynamoStorage
from main import check_config, format_message, run_check
from models import FreeGame
from storage import JsonStorage
from telegram_bot import TelegramClient, TelegramError

GAME = FreeGame(
    id="abc",
    namespace="ns",
    title="Game",
    url="https://store.epicgames.com/en-US/p/game",
    original_price="$19.99",
    start=datetime(2026, 1, 1, 15, tzinfo=UTC),
    end=datetime(2026, 1, 8, 15, tzinfo=UTC),
)


def make_client(storage, bot) -> TelegramClient:
    return TelegramClient("t", storage, cast(telebot.TeleBot, bot))


class FakeBot:
    def __init__(self, updates=(), fail_for=(), error=None):
        self.error = error or RuntimeError("network down")
        self.updates = list(updates)
        self.fail_for = set(fail_for)
        self.sent = []
        self.offsets = []

    def get_updates(self, offset=None, **kwargs):
        self.offsets.append(offset)
        return [u for u in self.updates if offset is None or u.update_id >= offset]

    def send_message(self, chat_id, text):
        if chat_id in self.fail_for:
            raise self.error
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


def message_update(uid, chat_id, text="hello", migrate_to=None):
    return SimpleNamespace(
        update_id=uid,
        my_chat_member=None,
        message=SimpleNamespace(
            text=text, chat=SimpleNamespace(id=chat_id), migrate_to_chat_id=migrate_to
        ),
    )


def test_format_message_without_original_price():
    assert format_message(replace(GAME, original_price="")) == (
        "Game is FREE on Epic Games Store until 2026-01-08 15:00 UTC. "
        "https://store.epicgames.com/en-US/p/game"
    )


def test_format_message():
    assert format_message(GAME) == (
        "Game is FREE on Epic Games Store until 2026-01-08 15:00 UTC "
        "(was $19.99). https://store.epicgames.com/en-US/p/game"
    )


def test_collect_chats_any_message_and_membership(tmp_path):
    bot = FakeBot(
        [
            member_update(10, -1, "member"),
            member_update(11, -2, "kicked"),
            message_update(12, 7, "just chatting"),
        ]
    )
    storage = JsonStorage(tmp_path)
    client = make_client(storage, bot)
    assert client.collect_chats() == [-1, 7]
    assert storage.list_chats() == [-1, 7]
    assert bot.offsets[-1] == 13  # acknowledged
    assert client.collect_chats() == []


def test_bot_removed_unregisters_chat(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(-1)
    bot = FakeBot([member_update(1, -1, "left")])
    make_client(storage, bot).collect_chats()
    assert storage.list_chats() == []


def test_known_chat_is_not_new(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(7)
    bot = FakeBot([message_update(1, 7)])
    assert make_client(storage, bot).collect_chats() == []


def test_group_migration_replaces_chat_id(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(-1)
    bot = FakeBot([message_update(1, -1, migrate_to=-100)])
    make_client(storage, bot).collect_chats()
    assert storage.list_chats() == [-100]


def test_new_game_sent_once(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    bot = FakeBot()
    client = make_client(storage, bot)
    run_check(storage, client, [GAME])
    run_check(storage, client, [GAME])
    assert len(bot.sent) == 1
    assert storage.has_game(GAME.id, GAME.start)


def test_new_chat_gets_current_games_even_if_already_announced(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    storage.save_game(GAME)
    storage.add_chat(2)
    bot = FakeBot()
    run_check(storage, make_client(storage, bot), [GAME], new_chats=[2])
    assert bot.sent == [(2, format_message(GAME))]


def test_new_chat_and_new_game_no_duplicate(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    storage.add_chat(2)
    bot = FakeBot()
    run_check(storage, make_client(storage, bot), [GAME], new_chats=[2])
    assert sorted(c for c, _ in bot.sent) == [1, 2]


def test_failing_chat_does_not_stop_others(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    storage.add_chat(2)
    bot = FakeBot(fail_for=[1])
    make_client(storage, bot).send_to_all("hi")
    assert bot.sent == [(2, "hi")]


def api_error(code):
    return ApiTelegramException(
        "sendMessage", None, {"error_code": code, "description": "Forbidden"}
    )


def test_403_removes_chat_but_other_errors_keep_it(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    storage.add_chat(2)
    storage.add_chat(3)
    make_client(storage, FakeBot(fail_for=[1], error=api_error(403))).send_to_all("x")
    assert storage.list_chats() == [2, 3]
    make_client(storage, FakeBot(fail_for=[2], error=api_error(429))).send_to_all("x")
    make_client(storage, FakeBot(fail_for=[3])).send_to_all("x")
    assert storage.list_chats() == [2, 3]


def test_check_config_ok():
    assert check_config("token", "dynamodb") == []
    assert check_config("token", "json") == []


def test_check_config_reports_all_problems():
    problems = check_config("", "sqlite")
    assert len(problems) == 2
    assert "TELEGRAM_BOT_API_KEY" in problems[0] and "STORAGE_BACKEND" in problems[1]


def test_main_exits_before_fetching_when_misconfigured(monkeypatch):
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY", "")

    def boom():
        raise AssertionError("Epic must not be called")

    monkeypatch.setattr(main_module, "fetch_free_games", boom)
    with pytest.raises(SystemExit) as exc:
        main_module.main()
    assert exc.value.code == 1


def test_main_exits_when_storage_check_fails(monkeypatch, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY", "token")
    monkeypatch.setattr(main_module, "STORAGE_BACKEND", "json")
    monkeypatch.setattr(main_module, "DATA_DIR", str(blocker / "data"))
    monkeypatch.setattr(main_module, "fetch_free_games", lambda: 1 / 0)
    with pytest.raises(SystemExit) as exc:
        main_module.main()
    assert exc.value.code == 1


def test_make_storage_selects_backend(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "DATA_DIR", str(tmp_path))
    assert isinstance(main_module.make_storage("json"), JsonStorage)


def test_run_raises_config_error_instead_of_exiting(monkeypatch):
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY", "")
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY_PARAM", None)
    with pytest.raises(ConfigError, match="TELEGRAM_BOT_API_KEY"):
        main_module.run()


def test_resolve_token_prefers_env_then_ssm(monkeypatch):
    monkeypatch.setattr(main_module, "AWS_REGION", "us-east-1")
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY_PARAM", "/bot/token")
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY", "from-env")
    assert main_module.resolve_token() == "from-env"
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY", "")
    monkeypatch.setattr(main_module, "get_ssm_parameter", lambda name, region: "ssm")
    assert main_module.resolve_token() == "ssm"


def test_make_storage_skips_table_creation_when_disabled(monkeypatch):
    monkeypatch.setattr(main_module, "AWS_REGION", "us-east-1")
    monkeypatch.setattr(main_module, "DYNAMODB_CREATE_TABLE", False)

    def boom(table):
        raise AssertionError("must not create the table")

    monkeypatch.setattr(main_module, "ensure_table", boom)
    assert isinstance(main_module.make_storage("dynamodb"), DynamoStorage)


def test_resolve_token_strips_whitespace(monkeypatch):
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY", "123:abc\r\n")
    assert main_module.resolve_token() == "123:abc"


def test_game_not_saved_if_every_send_fails_then_retried(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    storage.add_chat(2)
    run_check(storage, make_client(storage, FakeBot(fail_for=[1, 2])), [GAME])
    assert not storage.has_game(GAME.id, GAME.start)
    bot = FakeBot()
    run_check(storage, make_client(storage, bot), [GAME])
    assert sorted(c for c, _ in bot.sent) == [1, 2]
    assert storage.has_game(GAME.id, GAME.start)


def test_game_saved_if_at_least_one_chat_received_it(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    storage.add_chat(2)
    run_check(storage, make_client(storage, FakeBot(fail_for=[1])), [GAME])
    assert storage.has_game(GAME.id, GAME.start)


def test_game_saved_when_there_are_no_chats(tmp_path):
    storage = JsonStorage(tmp_path)
    run_check(storage, make_client(storage, FakeBot()), [GAME])
    assert storage.has_game(GAME.id, GAME.start)


def test_game_saved_when_only_a_new_chat_got_it(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(2)
    bot = FakeBot()
    run_check(storage, make_client(storage, bot), [GAME], new_chats=[2])
    assert bot.sent == [(2, format_message(GAME))]
    assert storage.has_game(GAME.id, GAME.start)


def test_game_not_saved_if_new_chat_greeting_fails(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(2)
    bot = FakeBot(fail_for=[2])
    run_check(storage, make_client(storage, bot), [GAME], new_chats=[2])
    assert not storage.has_game(GAME.id, GAME.start)


def test_game_not_saved_if_all_chats_were_unreachable_403(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    bot = FakeBot(fail_for=[1], error=api_error(403))
    run_check(storage, make_client(storage, bot), [GAME])
    assert storage.list_chats() == []
    assert not storage.has_game(GAME.id, GAME.start)
    run_check(storage, make_client(storage, FakeBot()), [GAME])  # nobody left
    assert storage.has_game(GAME.id, GAME.start)


def test_send_reports_delivery(tmp_path):
    storage = JsonStorage(tmp_path)
    storage.add_chat(1)
    assert make_client(storage, FakeBot()).send(1, "x") is True
    assert make_client(storage, FakeBot(fail_for=[1])).send(1, "x") is False
    assert make_client(storage, FakeBot()).send_to_all("x") == 1


def test_chat_limits_keep_room_for_private_chats(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(telegram_bot, "MAX_CHATS", 4)
    monkeypatch.setattr(telegram_bot, "MAX_GROUPS", 2)
    groups = [member_update(i, -i, "member") for i in range(1, 6)]
    people = [message_update(10 + i, i) for i in range(1, 4)]
    storage = JsonStorage(tmp_path)
    client = make_client(storage, FakeBot(groups + people))
    assert client.collect_chats() == [-1, -2, 1, 2]
    assert storage.list_chats() == [-1, -2, 1, 2]
    assert "ignored 4 new chat(s)" in caplog.text


def test_leaving_frees_a_place(tmp_path, monkeypatch):
    monkeypatch.setattr(telegram_bot, "MAX_GROUPS", 1)
    storage = JsonStorage(tmp_path)
    storage.add_chat(-1)
    bot = FakeBot([member_update(1, -1, "left"), member_update(2, -2, "member")])
    assert make_client(storage, bot).collect_chats() == [-2]


def test_group_migration_works_when_full(tmp_path, monkeypatch):
    monkeypatch.setattr(telegram_bot, "MAX_CHATS", 1)
    storage = JsonStorage(tmp_path)
    storage.add_chat(-1)
    bot = FakeBot([message_update(1, -1, migrate_to=-100)])
    make_client(storage, bot).collect_chats()
    assert storage.list_chats() == [-100]


def test_messages_from_known_chats_do_not_write(tmp_path, monkeypatch):
    storage = JsonStorage(tmp_path)
    storage.add_chat(7)

    def boom(chat_id):
        raise AssertionError("must not write")

    monkeypatch.setattr(storage, "add_chat", boom)
    make_client(storage, FakeBot([message_update(1, 7)])).collect_chats()


def test_update_flood_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(telegram_bot, "MAX_UPDATE_BATCHES", 3)

    class EndlessBot(FakeBot):
        def get_updates(self, offset=None, **kwargs):
            self.offsets.append(offset)
            return [message_update(len(self.offsets), 7)]

    bot = EndlessBot()
    assert make_client(JsonStorage(tmp_path), bot).collect_chats() == [7]
    assert len(bot.offsets) == 3


def test_private_chats_are_messaged_before_groups(tmp_path):
    storage = JsonStorage(tmp_path)
    for chat_id in (-2, -1, 5):
        storage.add_chat(chat_id)
    bot = FakeBot()
    make_client(storage, bot).send_to_all("hi")
    assert bot.sent[0] == (5, "hi")


def test_token_never_leaks_in_logs_or_tracebacks(tmp_path, monkeypatch, caplog):
    token = "123456789:not-a-real-token"
    storage = JsonStorage(tmp_path)
    # Closed local port: a real `requests` error, which quotes the request URL.
    monkeypatch.setattr(apihelper, "API_URL", "http://127.0.0.1:9/bot{0}/{1}")
    client = TelegramClient(token, storage)

    assert client.send(1, "x") is False
    assert "ConnectionError" in caplog.text
    assert token not in caplog.text

    with pytest.raises(TelegramError) as exc:
        client.collect_chats()
    trace = "".join(traceback.format_exception(exc.value))
    assert "<token>" in trace
    assert token not in trace
