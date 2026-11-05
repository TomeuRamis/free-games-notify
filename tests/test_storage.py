from datetime import datetime, timezone

from models import FreeGame
from storage import JsonStorage


def make_game(start_day: int = 1) -> FreeGame:
    return FreeGame(
        id="abc",
        namespace="ns",
        title="Game",
        url="https://store.epicgames.com/en-US/p/game",
        original_price="$19.99",
        start=datetime(2026, 1, start_day, 15, tzinfo=timezone.utc),
        end=datetime(2026, 1, start_day + 7, 15, tzinfo=timezone.utc),
    )


def test_empty_storage(tmp_path):
    s = JsonStorage(tmp_path / "data")
    assert s.list_chats() == []
    assert not s.has_game("abc", make_game().start)


def test_save_and_has_game(tmp_path):
    s = JsonStorage(tmp_path / "data")
    game = make_game()
    s.save_game(game)
    assert s.has_game(game.id, game.start)


def test_same_game_new_promotion_is_new(tmp_path):
    s = JsonStorage(tmp_path)
    s.save_game(make_game(1))
    assert not s.has_game("abc", make_game(15).start)


def test_save_game_is_idempotent(tmp_path):
    s = JsonStorage(tmp_path)
    s.save_game(make_game())
    s.save_game(make_game())
    assert len(s._read(s.games_file)) == 1


def test_chats_deduplicated_and_persisted(tmp_path):
    s = JsonStorage(tmp_path)
    s.add_chat(-100)
    s.add_chat(-100)
    s.add_chat(5)
    assert JsonStorage(tmp_path).list_chats() == [-100, 5]


def test_add_chat_reports_new_and_remove_chat(tmp_path):
    s = JsonStorage(tmp_path)
    assert s.add_chat(1) is True
    assert s.add_chat(1) is False
    s.remove_chat(1)
    s.remove_chat(1)
    assert s.list_chats() == []
