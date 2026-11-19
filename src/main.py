import logging
import os
from collections.abc import Sequence
from pathlib import Path

from config import DATA_DIR, TELEGRAM_BOT_API_KEY
from epic import fetch_free_games
from models import FreeGame
from storage import JsonStorage, Storage
from telegram_bot import TelegramClient

log = logging.getLogger(__name__)


def format_message(game: FreeGame) -> str:
    end = game.end.strftime("%Y-%m-%d %H:%M UTC")
    return (
        f"{game.title} is FREE on Epic Games Store until {end} "
        f"(was {game.original_price}). {game.url}"
    )


def run_check(
    storage: Storage,
    client: TelegramClient,
    games: list[FreeGame],
    new_chats: Sequence[int] = (),
) -> None:
    """Greet new chats with all current games; announce unseen games to the rest."""
    for chat_id in new_chats:
        for game in games:
            client.send(chat_id, format_message(game))
    for game in games:
        if storage.has_game(game.id, game.start):
            continue
        log.info("New free game: %s", game.title)
        # New chats already got it above.
        client.send_to_all(format_message(game), exclude=new_chats)
        storage.save_game(game)


def check_config(token: str, data_dir: str) -> list[str]:
    """Return a human-readable problem for each invalid setting (empty if all OK).

    Checked up front so a misconfiguration fails before any message is sent;
    otherwise an unwritable data dir would make every run re-announce games.
    """
    problems = []
    if not token:
        problems.append(
            "TELEGRAM_BOT_API_KEY is not set (put it in .env or the environment)"
        )
    path = Path(data_dir)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        problems.append(f"DATA_DIR {data_dir!r} cannot be created: {e}")
    else:
        if not os.access(path, os.W_OK):
            problems.append(f"DATA_DIR {data_dir!r} is not writable")
    return problems


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    if problems := check_config(TELEGRAM_BOT_API_KEY, DATA_DIR):
        for problem in problems:
            log.error("Configuration error: %s", problem)
        raise SystemExit(1)
    storage = JsonStorage(DATA_DIR)
    client = TelegramClient(TELEGRAM_BOT_API_KEY, storage)
    # Fetch first: if Epic fails, pending Telegram updates stay unacknowledged.
    games = fetch_free_games()
    run_check(storage, client, games, client.collect_chats())


if __name__ == "__main__":
    main()
