# CLAUDE.md

Small Python 3.13 project (managed with `uv`): a one-shot script (cron-scheduled every 6/24 h, Docker-ready) that fetches free Epic Games Store games (active 100% promotions) and notifies all registered Telegram chats; any message registers a chat, which gets the current free games in that run. See README.md and PLAN.md.

## Commands

- Install: `uv sync`
- Run: `uv run free-games-notify` (console script `main:main`; `uv run python src/main.py` also works). Imports are flat, e.g. `from storage import ...`; new modules under `src/` must be added to `py-modules` in `pyproject.toml`.
- Tests: `uv run pytest` (`pythonpath = src` is set in `pyproject.toml`)

## Layout

- `src/config.py` — env vars via `python-dotenv`
- `src/models.py` — `FreeGame` dataclass
- `src/epic.py` — fetch + filter (`parse_free_games` is pure and tested)
- `src/storage.py` — `Storage` Protocol + `JsonStorage` (`data/games.json`, `data/chats.json`)
- `src/telegram_bot.py` — `TelegramClient`
- `src/main.py` — entry point (`run_check`)
- `tests/` — pytest, fixture in `tests/fixtures/`

## Conventions / gotchas

- Env vars: `TELEGRAM_BOT_API_KEY`, `DATA_DIR`. Load from `.env`. `DATA_DIR` defaults to `<repo>/data` (absolute, so the cwd doesn't matter); Docker sets it to `/data`.
- Never read, edit or commit `.env`, `.venv/` or `SDK/`.
- No import-time side effects; everything runs from `main()` under `if __name__ == "__main__":`.
- Keep it small and simple; other code depends only on the `Storage` protocol.

## Development

- `./PLAN.md` has the plan. After completing a task, update it to keep track.
