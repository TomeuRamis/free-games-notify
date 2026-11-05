# free-games-notify

A one-shot Python script that checks the Epic Games Store for games that are **free right now** (active temporary promotion with price 0) and announces each new one to every Telegram chat the bot is in. Schedule it externally (cron / Task Scheduler) once a day.

## How it works

1. `epic.py` calls the Epic API ([`epicstore-api`](https://pypi.org/project/epicstore-api/)) and keeps games with an active promotion that sets the price to 0. Upcoming promotions and always-free games are ignored.
2. `telegram_bot.py` records chats from pending Telegram updates (bot added to a group, `/start`).
3. Games not yet stored (same id + promotion start) are sent to all chats and saved in `data/games.json`.

## Layout

```
src/
├── config.py        # env vars (.env)
├── models.py        # FreeGame dataclass
├── epic.py          # fetch + filter free games
├── storage.py       # Storage protocol + JsonStorage
├── telegram_bot.py  # TelegramClient: collect chats, send to all
└── main.py          # entry point
tests/               # pytest
data/                # games.json, chats.json (git-ignored)
```

## Configuration

| Variable               | Description                                  |
| ---------------------- | -------------------------------------------- |
| `TELEGRAM_BOT_API_KEY` | Telegram bot token (from @BotFather)         |
| `DATA_DIR`             | Directory for JSON data files (default `data`) |

Put them in a git-ignored `.env` file.

## Running

```bash
uv sync
cd src && uv run python main.py   # run the check
uv run pytest                     # tests
```

## Notes

- Telegram keeps unread updates for 24 h, so a group added right after a run may be missed if the next run is more than a day later.
- Docker files are outdated (see PLAN.md, future work).
