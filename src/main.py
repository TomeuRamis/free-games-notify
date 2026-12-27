import logging
from collections.abc import Sequence

from config import (
    AWS_REGION,
    DATA_DIR,
    DYNAMODB_CREATE_TABLE,
    DYNAMODB_ENDPOINT_URL,
    DYNAMODB_TABLE,
    STORAGE_BACKEND,
    TELEGRAM_BOT_API_KEY,
    TELEGRAM_BOT_API_KEY_PARAM,
    ConfigError,
    get_ssm_parameter,
)
from dynamo_setup import ensure_table
from dynamo_storage import DynamoStorage
from epic import fetch_free_games
from models import FreeGame
from storage import JsonStorage, Storage, StorageError
from telegram_bot import TelegramClient

log = logging.getLogger(__name__)


def format_message(game: FreeGame) -> str:
    """Return the announcement text; the old price is left out if unknown."""
    end = game.end.strftime("%Y-%m-%d %H:%M UTC")
    price = f" (was {game.original_price})" if game.original_price else ""
    return f"{game.title} is FREE on Epic Games Store until {end}{price}. {game.url}"


def run_check(
    storage: Storage,
    client: TelegramClient,
    games: list[FreeGame],
    new_chats: Sequence[int] = (),
) -> None:
    """Greet new chats with all current games; announce unseen games to the rest.

    A game is saved as announced only if it reached at least one chat, or there
    was nobody to tell (a chat registered later is greeted with the current
    games anyway). If every send failed it is not saved, so the next run retries.
    """
    greeted = dict.fromkeys(games, 0)
    for chat_id in new_chats:
        for game in games:
            greeted[game] += client.send(chat_id, format_message(game))
    for game in games:
        if storage.has_game(game.id, game.start):
            continue
        log.info("New free game: %s", game.title)
        others = [c for c in storage.list_chats() if c not in new_chats]
        # New chats already got it above.
        delivered = greeted[game] + client.send_to_all(
            format_message(game), exclude=new_chats
        )
        if delivered or not (others or new_chats):
            storage.save_game(game)
        else:
            log.warning("Could not deliver %s to any chat; will retry", game.title)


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

    A missing DynamoDB table is created unless `DYNAMODB_CREATE_TABLE` is false.

    Raises `StorageError` if the backend cannot be set up.
    """
    if backend == "json":
        return JsonStorage(DATA_DIR)
    storage = DynamoStorage(DYNAMODB_TABLE, AWS_REGION, DYNAMODB_ENDPOINT_URL)
    if DYNAMODB_CREATE_TABLE and ensure_table(storage.table):
        log.info("Created DynamoDB table %s", DYNAMODB_TABLE)
    return storage


def resolve_token() -> str:
    """Return the bot token from `TELEGRAM_BOT_API_KEY` or, failing that, SSM.

    Returns an empty string if neither is configured (reported by `check_config`).

    Raises:
        ConfigError: if the SSM parameter is configured but cannot be read.
    """
    if TELEGRAM_BOT_API_KEY or not TELEGRAM_BOT_API_KEY_PARAM:
        token = TELEGRAM_BOT_API_KEY
    else:
        token = get_ssm_parameter(TELEGRAM_BOT_API_KEY_PARAM, AWS_REGION)
    return token.strip()  # e.g. a trailing "\r" from a CRLF .env breaks the bot


def run() -> None:
    """Validate the configuration and run one check (shared by CLI and Lambda).

    Raises:
        ConfigError: invalid configuration or unreadable secret.
        StorageError: the storage backend is unusable.
    """
    token = resolve_token()
    if problems := check_config(token, STORAGE_BACKEND):
        raise ConfigError("; ".join(problems))
    storage = make_storage(STORAGE_BACKEND)
    storage.check()
    client = TelegramClient(token, storage)
    # Fetch first: if Epic fails, pending Telegram updates stay unacknowledged.
    games = fetch_free_games()
    run_check(storage, client, games, client.collect_chats())


def main() -> None:
    """Command-line entry point: run once, exit with status 1 on setup errors."""
    logging.basicConfig(level=logging.INFO)
    try:
        run()
    except (ConfigError, StorageError) as e:
        log.error("%s: %s", type(e).__name__, e)
        raise SystemExit(1) from e


if __name__ == "__main__":
    main()
