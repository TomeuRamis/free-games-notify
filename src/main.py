import logging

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


def run_check(storage: Storage, client: TelegramClient, games: list[FreeGame]) -> None:
    client.collect_chats()
    for game in games:
        if storage.has_game(game.id, game.start):
            continue
        log.info("New free game: %s", game.title)
        client.send_to_all(format_message(game))
        storage.save_game(game)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    storage = JsonStorage(DATA_DIR)
    client = TelegramClient(TELEGRAM_BOT_API_KEY, storage)
    run_check(storage, client, fetch_free_games())


if __name__ == "__main__":
    main()
