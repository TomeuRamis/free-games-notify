# free-games-telegram

A one-shot Python script that checks the Epic Games Store for games that are **free right now** (active temporary promotion with price 0) and announces each new one to every Telegram chat the bot is in. Any chat that writes to the bot (or any group the bot is added to) is registered and receives the currently free games on the next run. Schedule it externally (cron / Task Scheduler) every 6 or 24 hours.

## How it works

1. `epic.py` calls the Epic API ([`epicstore-api`](https://pypi.org/project/epicstore-api/)) and keeps games with an active promotion that sets the price to 0. Upcoming promotions and always-free games are ignored. Holiday giveaways, which Epic lists with an original price of 0, are included (announced without the old price).
2. `telegram_bot.py` reads pending Telegram updates: **any message** or being added to a (private) group registers the chat in storage; being removed unregisters it. At most 500 chats are registered, of which 250 groups (`MAX_CHATS`, `MAX_GROUPS`); more are ignored and logged, so strangers cannot flood the bot. A chat that rejects a message with HTTP 403 (bot blocked or kicked) is unregistered too.
3. A chat registered in this run receives all currently free games.
4. Games not yet stored (same id + promotion start) are sent to all other chats and saved in storage, but only if at least one chat received them (or no chat is registered); if every send fails the game is retried on the next run.

## Layout

```
src/
├── config.py        # env vars (.env)
├── models.py        # FreeGame dataclass
├── epic.py          # fetch + filter free games
├── storage.py       # Storage protocol + JsonStorage
├── dynamo_storage.py # DynamoStorage (default backend)
├── dynamo_setup.py  # ensure_table: create the DynamoDB table if missing
├── telegram_bot.py  # TelegramClient: collect chats, send to all
├── handler.py       # AWS Lambda entry point (lambda_handler)
└── main.py          # entry point
tests/               # pytest
data/                # games.json, chats.json (json backend only, git-ignored)
```

## Configuration

| Variable               | Description                                  |
| ---------------------- | -------------------------------------------- |
| `TELEGRAM_BOT_API_KEY` | Telegram bot token (from @BotFather), required |
| `STORAGE_BACKEND`      | `dynamodb` (default) or `json`               |
| `DYNAMODB_TABLE`       | DynamoDB table name (default `free-games-notify`) |
| `AWS_REGION`           | Optional; otherwise the standard AWS config (`AWS_DEFAULT_REGION`, `~/.aws/config`) |
| `DYNAMODB_CREATE_TABLE`| Create the table on startup if missing (default `true`; the AWS deployment sets `false` because the IaC owns the table) |
| `TELEGRAM_BOT_API_KEY_PARAM` | Optional; name of an SSM SecureString parameter holding the token, used when `TELEGRAM_BOT_API_KEY` is not set (Lambda) |
| `DYNAMODB_ENDPOINT_URL`| Optional; custom endpoint, e.g. DynamoDB Local |
| `DATA_DIR`             | `json` backend only: directory for the JSON files (default `<repo>/data`, independent of the working directory) |

AWS credentials are read the usual way (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` in `.env`, `~/.aws`, or an IAM role). The IAM identity needs `dynamodb:GetItem`, `PutItem`, `DeleteItem`, `Query` and `DescribeTable` (plus `CreateTable` for the first run) on the table.

Put them in a git-ignored `.env` file (see `.env.example`). The script validates the configuration first and exits with status 1 and a clear log message if the token is missing `STORAGE_BACKEND` is invalid, or the storage is unusable (DynamoDB table missing or unreachable, `DATA_DIR` not writable), before contacting Epic or Telegram.

## DynamoDB table

The script creates the table on startup if it is missing (`dynamo_setup.py`): single table, string keys `pk` and `sk`, on-demand billing; chats are `CHAT`/`<chat id>`, games `GAME`/`<id>#<promotion start>`. The first run therefore also needs `dynamodb:CreateTable`; once the table exists you can drop that permission. To create it by hand instead:

```bash
aws dynamodb create-table --table-name free-games-notify \
  --attribute-definitions AttributeName=pk,AttributeType=S AttributeName=sk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH AttributeName=sk,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST
```

For local development without AWS use `STORAGE_BACKEND=json`, or the local Docker stack below.

### Local test stack

`docker-compose.local.yml` runs the bot against a DynamoDB Local container (the bot depends on it and creates the table itself). It only needs `TELEGRAM_BOT_API_KEY` in `.env`:

```bash
docker compose -f docker-compose.local.yml run --rm bot   # one check; builds the image on first use
docker compose -f docker-compose.local.yml down           # stop DynamoDB, keep the data
docker compose -f docker-compose.local.yml down -v        # ...and delete the data
```

## Running

```bash
uv sync                           # also installs the `free-games-telegram` command (editable)
uv run free-games-telegram        # run the check (from the repo)
uv run pytest                     # tests
```

`uv run python src/main.py` also works. From another directory use
`uv run --project /path/to/free-games-telegram free-games-telegram`, call
`/path/to/free-games-telegram/.venv/Scripts/free-games-telegram` (`.venv/bin/` on Linux/macOS) directly, or run
`uv tool install --editable .` once to get a global command. Keep the install editable: `.env` and the default
`data/` are located relative to the repo.

## Docker

```bash
docker compose build
docker compose run --rm bot   # one run; schedule this with host cron
```

Example crontab (every 6 h): `0 */6 * * * cd /path/to/free-games-telegram && docker compose run --rm bot`. Reads `TELEGRAM_BOT_API_KEY` from `.env`; with the default DynamoDB backend add the AWS credentials (and region) to `.env`; with `STORAGE_BACKEND=json` data persists in `./data` (mounted at `/data`). The container runs as uid 1000, which must be able to write there: create it first with `mkdir -p data`, and if an older version left files owned by root (or your uid is not 1000) run `sudo chown -R 1000 data`.

## Notes

- Telegram keeps unread updates for 24 h: run at least once a day, or chats that wrote/added the bot in between may be missed.
- To let the bot see all messages in a group (not just commands), disable privacy mode in @BotFather (`/setprivacy`). Being added to a group registers it regardless.
- Add the bot to a group via the group's "Add member" menu; it must be allowed to join groups (`/setjoingroups`).

## Deploying to AWS (free tier)

Full guide (architecture, requirements, every step, costs, risks): [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

`infra/` is an AWS CDK (Python) app: a DynamoDB table (provisioned 1 RCU/1 WCU, inside the always-free tier), a Lambda (zip built locally with `uv`, no Docker or ECR) and an EventBridge rule that runs it every 6 hours, with 14-day log retention. The Lambda is not in a VPC (a NAT gateway would cost money) and gets least-privilege IAM; the table is owned by the stack, so `DYNAMODB_CREATE_TABLE=false` there.

Prerequisites: Node.js 22 (for the CDK CLI), `uv`, the AWS CLI and credentials for a test account. `npx aws-cdk@2 synth` (no AWS access needed) builds the bundle and the template and is a good first check before deploying.

```bash
uv sync --group infra
read -rsp 'Bot token: ' TOKEN                    # not echoed, not in the shell history
printf %s "$TOKEN" | aws ssm put-parameter --name /free-games-notify/telegram-bot-token \
  --type SecureString --value file:///dev/stdin # once; CloudFormation cannot create SecureStrings
unset TOKEN
cd infra
npx aws-cdk@2 bootstrap                          # once per account/region
aws iam create-policy --policy-name free-games-notify-boundary \
  --policy-document file://policies/lambda-boundary.json      # once; the stack refers to it
npx aws-cdk@2 deploy
aws lambda invoke --function-name <FunctionName output> /dev/null   # run once by hand
npx aws-cdk@2 destroy                            # remove everything (the table is deleted too)
```

Tests for the stack run with `uv run pytest` (they use `Code.from_inline`, no bundling or AWS access; the CDK library needs Node on the PATH).

### Budget alert

The budget is created with the AWS CLI rather than CDK: CloudFormation does not offer `AWS::Budgets::Budget` in every region (not in `eu-north-1`), and some organizations block `us-east-1`, where a separate stack would have to live. A $1/month budget that emails at 80% of actual spend:

```bash
aws budgets create-budget --account-id "$(aws sts get-caller-identity --query Account --output text)" \
  --budget '{"BudgetName":"free-games-notify-monthly","BudgetLimit":{"Amount":"1","Unit":"USD"},"TimeUnit":"MONTHLY","BudgetType":"COST"}' \
  --notifications-with-subscribers '[{"Notification":{"NotificationType":"ACTUAL","ComparisonOperator":"GREATER_THAN","Threshold":80,"ThresholdType":"PERCENTAGE"},"Subscribers":[{"SubscriptionType":"EMAIL","Address":"you@example.com"}]}]'
```

### Gotchas

- The bundle must stay under Lambda's 250 MB unzipped limit: `bundling.py` exports only runtime dependencies (`--no-default-groups`, otherwise the CDK libraries from the `infra` group end up in the zip) and fails at synth if the limit is exceeded.
- If your `.env` has Windows line endings, a copied token may end in `\r`; the code strips whitespace from the token.

### Automatic deployment (GitHub Actions)

`.github/workflows/deploy.yml` deploys the stack on every push to `main` that touches `src/`, `infra/`, `pyproject.toml` or `uv.lock` (and can be started by hand from the Actions tab). It first runs the CI workflow (lint, format, types, tests) and only deploys if it passes; deployments never run in parallel. Pushes to other branches and pull requests only run CI.

GitHub logs in to AWS with the access keys of a dedicated IAM user (`DeployUserStack`) that can do nothing except assume the CDK bootstrap roles. OIDC (keyless) would be preferable, but it needs `iam:CreateOpenIDConnectProvider`, which some organizations deny with a service control policy (it was blocked in this project's account). If you can use OIDC, prefer it: swap the user for an OIDC provider plus a role trusted only for your repository and the `main` branch, and use `role-to-assume` in `deploy.yml`.

One-time setup:

1. Create the user and one access key (needs your AWS credentials):
   ```bash
   cd infra && npx aws-cdk@2 deploy FreeGamesNotifyDeployUser -c deploy_user=true
   aws iam create-access-key --user-name <UserName output>   # shows the secret once
   ```
2. In the repository settings (Settings > Secrets and variables > Actions) add the secrets `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` with the key's values. Optional repository variable `AWS_REGION` (default `eu-north-1`).
3. Restrict what deployments can do: [docs/DEPLOYMENT.md, section 7.8](docs/DEPLOYMENT.md#78-restrict-what-a-deployment-can-do). Its boundary policy must exist before the stack is deployed.
4. Rotate the key from time to time (create a new one, update the secrets, delete the old one with `aws iam delete-access-key`).
