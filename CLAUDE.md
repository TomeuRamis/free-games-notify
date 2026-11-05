# CLAUDE.md

Small Python 3.13 project (managed with `uv`) that fetches this week's free Epic Games Store games and notifies Telegram subscribers. Unfinished; see README.md for status and known issues.

## Commands

- Install: `uv sync`
- Fetch games: `cd src && uv run python request_games.py` (imports use `from dto...`, so run from `src/`)
- API: `uv run fastapi dev src/main.py`
- No tests or linter configured yet.

## Layout

- `src/request_games.py` — Epic API call (`epicstore_api`), formatting, Telegram sending
- `src/bot.py` — Telegram bot (`telebot`) that stores subscriber chat IDs
- `src/main.py` — FastAPI placeholder
- `src/dto/epicgamestore_dto.py` — dataclass DTOs for the Epic response
- `output/` — JSON data files (chat IDs, sample output)

## Conventions / gotchas

- Env vars: `TELEGRAM_BOT_API_KEY`, `CHATID_FILE`. Load from `.env`.
- Never read, edit or commit `.env`, `.venv/` or `SDK/` (Firebase credentials). `SDK/` is git-ignored.
- The goal is typed DTOs for the Epic API instead of raw dicts. `request_games()` still uses dict access on the DTOs and is currently broken; finish the migration rather than reverting it.
- `request_games.py` and `bot.py` have import-time side effects; avoid adding more, and prefer `if __name__ == "__main__":` guards when touching them.
- Keep `output/chatid.json` (chat IDs) separate from generated messages.

## Development

- The `./PLAN.md` file has the current plan for the implementation of this project.
- After completing a task, update the PLAN.md file to keep trak.