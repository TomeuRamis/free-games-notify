import logging
from collections.abc import Sequence

from config import (
    AWS_REGION,
    DATA_DIR,
    DYNAMODB_ENDPOINT_URL,
    DYNAMODB_TABLE,
    STORAGE_BACKEND,
    TELEGRAM_BOT_API_KEY,
)
from dynamo_setup import ensure_table
from dynamo_storage import DynamoStorage
from epic import fetch_free_games
from models import FreeGame
from storage import JsonStorage, Storage, StorageError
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


BACKENDS = ("dynamodb", "json")


def check_config(token: str, backend: str) -> list[str]:
    """Return a human-readable problem for each invalid setting (empty if all OK).

    Checked up front so a misconfiguration fails before any message is sent.
    Backend-specific problems are reported by `Storage.check()`.
    """
    problems = []
    if not token:
        problems.append(
            "TELEGRAM_BOT_API_KEY is not set (put it in .env or the environment)"
        )
    if backend not in BACKENDS:
        problems.append(
            f"STORAGE_BACKEND {backend!r} is invalid "
            f"(use one of: {', '.join(BACKENDS)})"
        )
    return problems


def make_storage(backend: str) -> Storage:
    """Build the storage selected by `STORAGE_BACKEND`.

    A missing DynamoDB table is created.

    Raises `StorageError` if the backend cannot be set up.
    """
    if backend == "json":
        return JsonStorage(DATA_DIR)
    storage = DynamoStorage(DYNAMODB_TABLE, AWS_REGION, DYNAMODB_ENDPOINT_URL)
    if ensure_table(storage.table):
        log.info("Created DynamoDB table %s", DYNAMODB_TABLE)
    return storage


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    if problems := check_config(TELEGRAM_BOT_API_KEY, STORAGE_BACKEND):
        for problem in problems:
            log.error("Configuration error: %s", problem)
        raise SystemExit(1)
    try:
        storage = make_storage(STORAGE_BACKEND)
        storage.check()
    except StorageError as e:
        log.error("Storage error: %s", e)
        raise SystemExit(1) from e
    client = TelegramClient(TELEGRAM_BOT_API_KEY, storage)
    # Fetch first: if Epic fails, pending Telegram updates stay unacknowledged.
    games = fetch_free_games()
    run_check(storage, client, games, client.collect_chats())


if __name__ == "__main__":
    main()
