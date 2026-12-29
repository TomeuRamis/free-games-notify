# PLAN.md — Project continuation & refactor

Read this first. Keep the codebase **small and simple**: no over-engineering, no speculative abstractions beyond the ones listed here. One agent works at a time.

## Goal

A cron-style Python script (run once per day) that:

1. Calls the Epic Games Store API.
2. Collects games whose **temporary promotion** sets the price to 0 and is **active now**.
3. Stores newly detected free games in a JSON file.
4. Sends a Telegram message about each new free game to every chat (groups) the bot is in.

## Requirements (decided)

- **Runtime:** one-shot script, scheduled externally every 6 or 24 h (host cron running `docker compose run --rm bot`). Not a long-running process. No scheduler library, **no FastAPI** (remove the dependency and `src/main.py`'s placeholder).
- **What counts as free:** only games with an *active* promotion where `price.totalPrice.discountPrice == 0`. `originalPrice` is not checked, because Epic lists its holiday giveaways ("Mystery Game") with an original price of 0. Always-free / free-to-play games without an active promotion and entries without `promotions` are ignored.
- **Upcoming promotions:** ignored (not announced, not stored). Announce only when the promotion is live.
- **Language/format:** English only, text only (no images).
- **Storage:** Access goes through a `Storage` abstraction. **DynamoDB is the default backend** (`DynamoStorage`); `JsonStorage` stays as an option (`STORAGE_BACKEND=json`) for local dev and tests.
- **Secrets:** `TELEGRAM_BOT_API_KEY` (and any chat IDs) come from environment variables / `.env` only. Never read, edit or commit `.env` or `.venv/`.
- **Dependencies:** add what is needed, prefer existing libraries over hand-rolled code, avoid extra packages. Expected: `python-dotenv`, `pytest` (dev). Keep `epicstore-api` and `pytelegrambotapi` (imported as `telebot`; the PyPI package called `telebot` is an unrelated add-on, do not use it). Remove `fastapi`.
- **Old data:** `output/chatid.json` and `output/free.json` were test files. Ignore/delete them; do not migrate.
- **Testing:** after completing a requirement, write a small test suite for that requirement.

## Target layout

```
src/
├── config.py        # load_dotenv(); TELEGRAM_BOT_API_KEY, DATA_DIR
├── models.py        # FreeGame dataclass
├── epic.py          # fetch + parse + filter -> list[FreeGame]
├── storage.py       # Storage Protocol + JsonStorage (data/ dir from DATA_DIR)
├── dynamo_storage.py # DynamoStorage (default)
├── dynamo_setup.py  # ensure_table (create table if missing)
├── telegram_bot.py  # TelegramClient: collect chats, send_to_all(text)
└── main.py          # entry point: run_check()  (guarded by __name__ == "__main__")
tests/               # pytest: epic filter, new-game detection, JsonStorage
data/                # games.json, chats.json  (git-ignored)
```

Replace the old `request_games.py`, `bot.py` and the 20-field DTO in `src/dto/` once the new modules work. No import-time side effects anywhere; everything runs from `main()`.

Run with `uv run free-games-telegram` (`[project.scripts]` → `main:main`, flat modules installed via setuptools `py-modules`; `uv run python src/main.py` also works). `python -m src.main` was rejected: it would require rewriting the flat imports.

## Design

### `FreeGame` (`models.py`)
Small dataclass with only the fields we use: `id`, `namespace`, `title`, `url`, `original_price` (formatted string, empty if Epic lists it as 0), `start` and `end` (timezone-aware `datetime`). Parse only these from the raw Epic dict (`seller` etc. are not needed). Dates in the API end in `Z`; use `datetime.fromisoformat` after replacing `Z` with `+00:00`.

The store URL uses the `en-US` locale and the page slug (`offerMappings[0].pageSlug`, falling back to `productSlug` / `urlSlug`). Without a usable slug (missing, or the `"[]"` of unrevealed mystery games) it is the free games page.

### `epic.py`
`fetch_free_games() -> list[FreeGame]`:
- `EpicGamesStoreAPI().get_free_games()["data"]["Catalog"]["searchStore"]["elements"]`
- Keep elements with `promotions` and a non-empty `promotions["promotionalOffers"]` whose `discountPercentage == 0` / `discountPrice == 0`.
- Keep the filter as a separate pure function so it is testable with a sample dict.

### `storage.py`
```python
class Storage(Protocol):
    def has_game(self, game_id: str, start: datetime) -> bool: ...
    def save_game(self, game: FreeGame) -> None: ...
    def list_chats(self) -> list[int]: ...
    def add_chat(self, chat_id: int) -> None: ...
```
`JsonStorage(data_dir)` (this snippet is simplified: `add_chat` returns `bool` and there is also `remove_chat`) implements it with `games.json` and `chats.json`, creating the directory/files on demand and writing atomically (write temp file, then replace). A game is "known" when the pair `(id, promotion start)` is stored, so the same game going free again later is announced again. A future `SqliteStorage` implements the same four methods; nothing else changes.

### `telegram_bot.py`
`TelegramClient(token, storage)`:
- `collect_chats()`: reads all pending updates; any message and `my_chat_member` updates (bot added to / removed from a group) register or unregister the chat, group migrations replace the chat id. Then acknowledges the updates. Runs at the start of every check, so no polling loop is needed.
- `send_to_all(text)`: sends to every chat in storage; one failing chat is logged and skipped, it must not stop the others. A chat that answers HTTP 403 (bot blocked/kicked, chat deleted) is removed from storage.
- Telegram bots cannot list the groups they are in; they must be recorded as above.

### `main.py` flow
```
storage = JsonStorage(DATA_DIR)
client  = TelegramClient(TOKEN, storage)
client.collect_chats()
for game in fetch_free_games():
    if not storage.has_game(game.id, game.start):
        client.send_to_all(format_message(game))
        storage.save_game(game)
```
Save the game after sending so a crash does not lose the notification. Use `logging` rather than `print`. Message format example:
`<title> is FREE on Epic Games Store until <end date UTC> (was <price>). <url>` (without the `(was <price>)` part if the original price is 0)

## Progress

Steps 1–6 done. **v2 done (still one-shot):** chat tracking on any message / group add / removal, chats registered in a run get the current free games, Dockerfile (uv) + docker-compose (run by host cron) + `.dockerignore`. **Packaging done:** `free-games-telegram` console script; `DATA_DIR` default is `<repo>/data`. **CI done:** GitHub Actions (ruff, ruff format, pyright, pytest). **Pre-deployment hardening:** fail fast on invalid config (missing `TELEGRAM_BOT_API_KEY`, uncreatable/unwritable `DATA_DIR`) before any network call; chats answering 403 are unregistered; **DynamoDB storage done:** `DynamoStorage` (single table, `pk`/`sk`, atomic `add_chat` via conditional put) is the default, `JsonStorage` selectable with `STORAGE_BACKEND=json`; `Storage.check()` verifies the backend at startup; the table is created automatically if missing (`dynamo_setup.ensure_table`); `docker-compose.local.yml` runs the bot against DynamoDB Local (verified: DynamoDB healthy, table auto-created and reused on the next run; only the real Telegram call is untested); 45 tests passing (DynamoDB and SSM tested with `moto`). **AWS prep (step 1 of the AWS plan) done in code:** `handler.lambda_handler`, token from SSM (`TELEGRAM_BOT_API_KEY_PARAM`), `DYNAMODB_CREATE_TABLE` flag, `main.run()` shared by CLI and Lambda. Docs de-staled (`.env.example` exists, abandoned `SDK/` references removed).

**Holiday giveaways fix (2026-12-27):** games with an original price of 0 are no longer skipped.

**Token redaction (2026-12-27):** `TelegramClient._call` raises a redacted `TelegramError` on network errors, so the request URL (which includes the bot token) never reaches the logs.

Verified: Docker image builds; local stack run with the real bot token against DynamoDB Local (table auto-created, free game stored); `lambda_handler` run end to end against DynamoDB Local; `cdk synth` with the real CDK CLI (Node 22 + `npx aws-cdk@2`) builds the zip bundle (39 MB unzipped) and a template with table, log group, role, function, schedule rule. Not done / not verified: nothing deployed to AWS yet (no AWS CLI/credentials set up); the SSM token path is only tested with moto; no chat has been registered yet in a real run (nobody wrote to the bot); `.env.example` does not yet list the new variables.

### Pre-deployment checklist (remaining)

1. Write to the bot / add it to the private group and run the local stack again to see a message arrive; then deploy to a test AWS account (see README, "Deploying to AWS") and invoke the Lambda once by hand. Add the new env vars to `.env.example`.
2. ~~Don't mark a game as announced if every send failed~~ done (`run_check` saves a game only if some chat received it or there was nobody to tell; otherwise the next run retries). Requests to Epic time out after 40 s (2026-12-27). Still open: log Epic API errors clearly and tolerate one malformed element.
3. Failure alerting for the cron job (e.g. healthchecks.io ping); run every 6 h rather than 24 h because of Telegram's 24 h update retention.
4. Pin the uv image version in the Dockerfile; consider building the image in CI.
5. ~~Depend on `pyTelegramBotAPI` directly instead of the `telebot` wrapper~~ done (2026-12-27), together with updates of `certifi`, `urllib3`, `requests` and `idna` for known vulnerabilities. The lock stays on `pytelegrambotapi` 4.29.1: newer versions pull in `aiohttp` and its dependencies, which the bot does not use.
6. Tests for `collect_chats` edge cases beyond the current ones; small send throttle if many chats.

## Steps

1. Update `pyproject.toml` (`uv add python-dotenv`, `uv add --dev pytest`, `uv remove fastapi`); add `data/` to `.gitignore`; add `.env.example` with placeholder values only.
2. Write `config.py`, `models.py`, `storage.py` (+ tests for `JsonStorage`).
3. Write `epic.py`; check it against the live API and save one trimmed sample response as a test fixture (no secrets in it).
4. Write `telegram_bot.py` and `main.py`.
5. Delete the old `request_games.py`, `bot.py`, `src/dto/`, `output/` test files.
6. Update `README.md` and `CLAUDE.md` (commands, layout, new conventions; remove stale known-issues).

## Open points to confirm with the user before or during implementation

- **Chat IDs vs. env vars:** the user said chat IDs should be private. The plan keeps them in `data/chats.json` (git-ignored, filled automatically). If the user prefers an env var such as `TELEGRAM_CHAT_IDS`, add it as an optional seed in `config.py`.
    - Keep the `data/chats.json` file. 
- **Docker image:** done (2026-12-27): unprivileged user, no capabilities, base images and uv pinned (first half of checklist item 4).
- **Update retention:** Telegram keeps unread updates for only 24 hours, so a daily run can miss a group added right after the previous run. Acceptable for now; revisit with a webhook or a longer-running bot if it becomes a problem.

## Roadmap: AWS deployment & more channels

**Update (supersedes the decisions below where they differ):** IaC lives in this repo under `infra/`, written with **AWS CDK (Python)**; Lambda is a **zip package** (no ECR) triggered by an EventBridge rule `rate(6 hours)`; DynamoDB is **provisioned 1 RCU/1 WCU** (always-free; on-demand is not); the bot token is an SSM SecureString created by hand. Order: (1) code prep for Lambda — done; (2) `infra/` CDK stack — **deployed** to eu-north-1 (account of the default AWS profile), Lambda invoked by hand: reads the token from SSM, saved the free game and registered the chat; the $1/month budget alert was created with the AWS CLI because CloudFormation lacks `AWS::Budgets::Budget` in eu-north-1 and `us-east-1` is blocked by an organization SCP; (3) deploy workflow (`.github/workflows/deploy.yml` + `DeployUserStack`) — written and tested; OIDC was tried first but the account's SCP denies `iam:CreateOpenIDConnectProvider`, so it uses an IAM user with access keys; actions, CDK CLI and uv are pinned, dependencies hash-checked and built before the AWS login (2026-12-27); **needs the one-time user deployment and the `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` secrets** (see README).

Decisions from the deployment discussion. Do the steps in order: abstractions first (testable locally), AWS last.

### Decisions

- **Scheduler:** Amazon EventBridge Scheduler (`rate(6 hours)` or `cron(...)`) invoking a Lambda. Free at this scale.
- **Public bot:** done (2026-12-27): registrations are capped (`MAX_CHATS` / `MAX_GROUPS`), private chats are messaged first, updates read per run are bounded, Lambda timeout 15 min.
- **Storage: DynamoDB, not SQLite and not JSON in S3.** Lambda's disk is ephemeral, so `JsonStorage` cannot persist there. SQLite on S3 has the same problem (download/upload the whole file, last write wins). JSON in S3 would work for the cron alone, but a public subscribe page introduces concurrent writers, and S3 has no atomic partial update (a read-modify-write race silently drops subscribers). DynamoDB gives per-item writes, conditional writes (`attribute_not_exists`) for dedup and atomic updates, and its always-free tier covers this project. `JsonStorage` stays for local dev and tests.
- **Channels:** Telegram (existing), email and RSS. A subscriber is `(channel, address, status, unsubscribe token)`, not just a chat id.
    - **Email:** Amazon SES (~$0.10 per 1,000 emails; new accounts start in a sandbox and need a production-access request). Double opt-in and a one-click unsubscribe link are mandatory (spam filters, EU law).
    - **RSS:** no per-subscriber data; regenerate `feed.xml` on every run and publish it as a static file in S3 (optionally behind CloudFront).
- **Public subscribe page (later):** static page on S3/CloudFront + API Gateway (or Lambda Function URL) + Lambda writing to DynamoDB. Add rate limiting / CAPTCHA from the start.
- **Cost guardrails:** do **not** put the Lambda in a VPC (a NAT gateway costs ~$32/month); set CloudWatch log retention (~14 days); create an AWS budget alert ($1–5).
- **Deploy permissions:** restricted with `infra/policies/` (2026-12-27), in place on AWS since 2026-12-29; the policies must be created by hand (docs/DEPLOYMENT.md, 7.8).
- **Secrets:** move `TELEGRAM_BOT_API_KEY` to SSM Parameter Store (SecureString) or Secrets Manager (optional for the first iteration).
- **Project name:** renamed from `free-games-notify` to `free-games-telegram` (2026-12-29); AWS resources and the default DynamoDB table keep the old name so the deployment and its data are untouched.
- **Infrastructure as code:** ~~AWS SAM~~ decided: AWS CDK (Python) in `infra/`.
- **Packaging:** ~~Lambda container image~~ decided: zip built with `uv` (no ECR cost); `handler.lambda_handler` calls `main.run`.
- **Failure alerting:** done on AWS (2026-12-27, CloudWatch alarm + SNS topic, subscribe an email by hand); still open for the host cron job (checklist item 3).

### Steps

1. **Notifier abstraction:** a `Notifier` protocol (Telegram, email, RSS publisher) next to `Storage`; `run_check` fans out over channels.
2. **Storage rework:** `Storage` moves from chats to subscribers (channel, address, status, token). Update `JsonStorage` and tests accordingly.
3. ~~`DynamoStorage`~~ done (single table, see above); the subscriber model (channel, address, status, token) is still to do.
4. **Email and RSS notifiers** (SES, static `feed.xml`).
5. ~~**Lambda handler + SAM template**~~ done as CDK stack (function, EventBridge schedule, DynamoDB table, S3 bucket for the feed, IAM, log retention, budget alert).
6. **Public subscribe page** with confirm/unsubscribe endpoints.

## Future work (out of scope now)

- Configurable language/locale for messages and store URLs.
- Game image/thumbnail in the Telegram message.
- Announcing upcoming promotions.
