# free-games-notify

A small Python project that queries the Epic Games Store for the games that are free this week and (eventually) notifies subscribers about them through a Telegram bot.

> **Status: work in progress / unfinished side project.** The pieces exist, but they are not wired together yet. See [Current state](#current-state) for what works and what doesn't.

## How it is meant to work

1. A script calls the Epic Games Store through [`epicstore-api`](https://pypi.org/project/epicstore-api/) and gets the current and upcoming promotional offers.
2. The raw API response is parsed into typed DTOs (dataclasses) instead of passing loose dicts around.
3. The free games are formatted into short messages (currently free, will be free from/until, always free).
4. A Telegram bot (`/start` or `/hello`) registers chat IDs, and every registered chat receives the messages.
5. A FastAPI app is the planned entry point to run this as a service (it only has a placeholder route for now).

## Project layout

```
src/
├── request_games.py          # Fetches free games from Epic and builds the notification text
├── bot.py                    # Telegram bot that stores the chat IDs of subscribers
├── main.py                   # FastAPI app (placeholder "Hello World" route)
└── dto/
    └── epicgamestore_dto.py  # Typed dataclasses for the Epic Games Store response
output/
├── chatid.json               # List of subscribed Telegram chat IDs
└── free.json                 # Last generated list of messages (sample output)
Dockerfile / docker-compose.yml
pyproject.toml / uv.lock      # Dependencies managed with uv
```

## Requirements

- Python 3.13
- [uv](https://docs.astral.sh/uv/) (recommended) — dependencies: `epicstore-api`, `fastapi`, `telebot`
- A Telegram bot token (create one with [@BotFather](https://t.me/BotFather))

## Configuration

Settings are read from environment variables (a local `.env` file is git-ignored):

| Variable                | Description                                                     |
| ----------------------- | --------------------------------------------------------------- |
| `TELEGRAM_BOT_API_KEY`  | Telegram bot token                                              |
| `CHATID_FILE`           | Path of the JSON file with the chat IDs (e.g. `output/chatid.json`) |

The `SDK/` folder (Firebase Admin credentials for a planned Firestore storage) is git-ignored and must never be committed.

## Running

```bash
uv sync

# Fetch the free games (and try to notify)
cd src && uv run python request_games.py

# FastAPI placeholder app
uv run fastapi dev src/main.py
```

`bot.py` has the `infinity_polling()` call commented out; uncomment it to run the bot and collect chat IDs.

## Current state

What works:
- The call to the Epic Games Store API.
- The DTO definitions and a small helper (`get_current_price`) in `src/dto/epicgamestore_dto.py`.

Known issues / TODO:
- **`request_games.py` is mid-refactor.** It builds `EpicGamesStore_dto` objects, but the notification code below still indexes them like dicts (`game["title"]`, `g.get("promotions")`), so `request_games()` fails. Nested objects (`seller`, `price`) are also not converted to their dataclasses, and enums/dates are not parsed (a commented-out `__init__` shows the previous approach). Consider `pydantic` or `dacite` for this.
- `request_games.py` runs code at import time (prints games and calls `request_games()`), and it writes the message list into the same file it later reads as the chat ID list (`CHATID_FILE`). The messages are not sent either — the bot just sends `"Hola"`.
- `bot.py` has a broken save handler (`open(..., "w")` without `as f`, and `json.dump` without the file object) and reads the chat ID file at import.
- `main.py` is just a placeholder; no scheduler runs the check periodically, and there is no tracking of already-notified games.
- The Dockerfile still uses `pip` with a beta Python image and doesn't match the `uv` setup; `docker-compose.yml` just runs `sleep`.
- The Firestore database mentioned in the commit history is not used in the current code.
- No tests.

## Ideas

- Run the check on a schedule (APScheduler / cron) and only notify about games not seen before.
- Store subscribers in Firestore instead of a JSON file.
- Expose the current free games through the FastAPI app.
