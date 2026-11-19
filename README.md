# free-games-notify

A one-shot Python script that checks the Epic Games Store for games that are **free right now** (active temporary promotion with price 0) and announces each new one to every Telegram chat the bot is in. Any chat that writes to the bot (or any group the bot is added to) is registered and receives the currently free games on the next run. Schedule it externally (cron / Task Scheduler) every 6 or 24 hours.

## How it works

1. `epic.py` calls the Epic API ([`epicstore-api`](https://pypi.org/project/epicstore-api/)) and keeps games with an active promotion that sets the price to 0. Upcoming promotions and always-free games are ignored.
2. `telegram_bot.py` reads pending Telegram updates: **any message** or being added to a (private) group registers the chat in `data/chats.json`; being removed unregisters it. A chat that rejects a message with HTTP 403 (bot blocked or kicked) is unregistered too.
3. A chat registered in this run receives all currently free games.
4. Games not yet stored (same id + promotion start) are sent to all other chats and saved in `data/games.json`.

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
| `TELEGRAM_BOT_API_KEY` | Telegram bot token (from @BotFather), required |
| `DATA_DIR`             | Directory for JSON data files (default `<repo>/data`, independent of the working directory) |

Put them in a git-ignored `.env` file (see `.env.example`). The script validates the configuration first and exits with status 1 and a clear log message if the token is missing or `DATA_DIR` cannot be created or written to, before contacting Epic or Telegram.

## Running

```bash
uv sync                           # also installs the `free-games-notify` command (editable)
uv run free-games-notify          # run the check (from the repo)
uv run pytest                     # tests
```

`uv run python src/main.py` also works. From another directory use
`uv run --project /path/to/free-games-notify free-games-notify`, call
`/path/to/free-games-notify/.venv/Scripts/free-games-notify` (`.venv/bin/` on Linux/macOS) directly, or run
`uv tool install --editable .` once to get a global command. Keep the install editable: `.env` and the default
`data/` are located relative to the repo.

## Docker

```bash
docker compose build
docker compose run --rm bot   # one run; schedule this with host cron
```

Example crontab (every 6 h): `0 */6 * * * cd /path/to/free-games-notify && docker compose run --rm bot`. Reads `TELEGRAM_BOT_API_KEY` from `.env`; data persists in `./data` (mounted at `/data`).

## Notes

- Telegram keeps unread updates for 24 h: run at least once a day, or chats that wrote/added the bot in between may be missed.
- To let the bot see all messages in a group (not just commands), disable privacy mode in @BotFather (`/setprivacy`). Being added to a group registers it regardless.
- Add the bot to a group via the group's "Add member" menu; it must be allowed to join groups (`/setjoingroups`).
