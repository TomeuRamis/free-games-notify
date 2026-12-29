# CLAUDE.md

Small Python 3.13 project (managed with `uv`): a one-shot script (cron-scheduled every 6/24 h, Docker-ready) that fetches free Epic Games Store games (active 100% promotions) and notifies all registered Telegram chats; any message registers a chat, which gets the current free games in that run. See README.md and PLAN.md.

## Commands

- Install: `uv sync`
- Run: `uv run free-games-telegram` (console script `main:main`; `uv run python src/main.py` also works). Imports are flat, e.g. `from storage import ...`; new modules under `src/` must be added to `py-modules` in `pyproject.toml`.
- Tests: `uv run pytest` (`pythonpath = src` is set in `pyproject.toml`)

## Layout

- `src/config.py` — env vars via `python-dotenv`
- `src/models.py` — `FreeGame` dataclass
- `src/epic.py` — fetch + filter (`parse_free_games` is pure and tested)
- `src/storage.py` — `Storage` Protocol, `StorageError` + `JsonStorage` (`data/games.json`, `data/chats.json`)
- `src/dynamo_storage.py` — `DynamoStorage` (default backend; single table, keys `pk`/`sk`), tested with `moto`
- `src/dynamo_setup.py` — `ensure_table`: creates the DynamoDB table if missing (called from `make_storage`)
- `infra/` — AWS CDK (Python) app: `stack.py` (table, Lambda, schedule, failure alarm), `bundling.py` (zip built with `uv`), `app.py`, `DeployUserStack` (IAM user whose keys the deploy workflow uses; OIDC is blocked by the account's SCP); `policies/` (permissions boundary and restricted CloudFormation policy, created by hand: a new kind of AWS resource must be added there too); run CDK commands from `infra/`; dependencies in the `infra` uv group; tests in `infra/tests/`
- `docs/DEPLOYMENT.md` — full deployment guide (architecture, setup steps, pipeline, costs, risk register); keep it in sync with `infra/` and the workflows
- `docker-compose.local.yml` — local stack: bot + DynamoDB Local
- `src/telegram_bot.py` — `TelegramClient`
- `src/main.py` — entry point (`run` = validate config + one check, shared by the CLI `main` and Lambda; `run_check`)
- `src/handler.py` — AWS Lambda entry point (`lambda_handler`)
- `tests/` — pytest, fixture in `tests/fixtures/`

## Conventions / gotchas

- Env vars: `TELEGRAM_BOT_API_KEY`, `STORAGE_BACKEND` (`dynamodb` default | `json`), `DYNAMODB_TABLE`, `AWS_REGION`, `DYNAMODB_ENDPOINT_URL`, `DYNAMODB_CREATE_TABLE`, `TELEGRAM_BOT_API_KEY_PARAM` (SSM alternative to the token), `DATA_DIR` (json only). Load from `.env`. `DATA_DIR` defaults to `<repo>/data` (absolute, so the cwd doesn't matter); Docker sets it to `/data`.
- Never read, edit or commit `.env` or `.venv/`.
- Don't filter on `originalPrice` in `parse_free_games`: Epic lists holiday giveaways ("Mystery Game") with an original price of 0. The active promotion is what excludes always-free games.
- No import-time side effects; everything runs from `main()` under `if __name__ == "__main__":`.
- Keep it small and simple; other code depends only on the `Storage` protocol.

## Development

- `./PLAN.md` has the plan. After completing a task, update it to keep track.
