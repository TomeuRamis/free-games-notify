# Deployment guide

How `free-games-notify` runs on AWS, how it was set up, what each piece does, and what can go wrong. Written to be read top to bottom once; use the table of contents to come back to a part.

1. [Overview](#1-overview)
2. [Architecture](#2-architecture)
3. [What happens in one run](#3-what-happens-in-one-run)
4. [Requirements](#4-requirements)
5. [The infrastructure (CDK stack)](#5-the-infrastructure-cdk-stack)
6. [How the code is packaged](#6-how-the-code-is-packaged)
7. [First-time setup, step by step](#7-first-time-setup-step-by-step)
8. [The deployment pipeline (GitHub Actions)](#8-the-deployment-pipeline-github-actions)
9. [Operating it](#9-operating-it)
10. [Cost](#10-cost)
11. [Security model and risks](#11-security-model-and-risks)
12. [Things that went wrong while building it](#12-things-that-went-wrong-while-building-it)
13. [Not verified / known gaps](#13-not-verified--known-gaps)
14. [Glossary](#14-glossary)

---

## 1. Overview

The app checks the Epic Games Store for games that are free right now and tells every Telegram chat that has talked to the bot (or added it to a group). It is a **one-shot script**: it starts, does one check, and exits. Nothing runs between checks.

In AWS it looks like this:

- An **EventBridge rule** wakes up every 6 hours.
- It starts a **Lambda function** (the same Python code you run locally).
- The function reads the bot token from **SSM Parameter Store**, reads and writes state in **DynamoDB**, asks Epic what is free, and sends messages through the **Telegram** API.
- Everything is defined as code with **AWS CDK (Python)** in `infra/`, and a **GitHub Actions** workflow redeploys it when you push to `main`.

Target: stay inside the AWS free tier (effectively $0/month at this scale).

## 2. Architecture

```
                    every 6 hours
   EventBridge rule ───────────────▶ Lambda function (Python 3.13, zip)
                                          │
              ┌───────────────────────────┼───────────────────────────┐
              ▼                           ▼                           ▼
   SSM Parameter Store            DynamoDB table               Internet (no VPC)
   /free-games-notify/            pk/sk, provisioned           ├─ Epic Games Store API
   telegram-bot-token             1 read / 1 write unit        └─ Telegram Bot API
   (SecureString, read once       (games announced +
    per run)                       registered chats)

   CloudWatch Logs: the function's logs, kept 14 days
```

Deployment side:

```
   you ── git push main ──▶ GitHub Actions
                              1. CI: lint, format, types, tests
                              2. deploy: log in with the deploy user's keys
                                         └▶ `cdk deploy FreeGamesNotify`
                                              │ assumes the CDK bootstrap roles
                                              ▼
                                         CloudFormation updates the stack
```

### Components

| Piece | What it is | Where it is defined |
| --- | --- | --- |
| Lambda function | Runs `handler.lambda_handler`, which calls `main.run()` | `infra/stack.py`, code in `src/` |
| EventBridge rule | `rate(6 hours)` trigger | `infra/stack.py` |
| DynamoDB table | State: announced games and registered chats | `infra/stack.py` (schema mirrors `src/dynamo_setup.py`) |
| SSM parameter | The Telegram bot token (SecureString) | **Created by hand**, not by CDK |
| Log group | CloudWatch logs, 14-day retention | `infra/stack.py` |
| IAM role of the function | Least-privilege permissions for the above | `infra/stack.py` |
| Budget | $1/month cost alert by email | **Created by hand** with the AWS CLI |
| Deploy user | IAM user whose keys GitHub Actions uses | `DeployUserStack` in `infra/stack.py` (key created by hand) |
| CDK bootstrap stack (`CDKToolkit`) | Roles + bucket that CDK needs in the account/region | Created by `cdk bootstrap` |

Region: **eu-north-1** (Stockholm) for the app. Nothing is in `us-east-1` (blocked by an organization policy in this account, see section 12).

## 3. What happens in one run

`src/handler.py` → `src/main.py:run()`:

1. **Resolve the token.** `TELEGRAM_BOT_API_KEY` if set (local), otherwise read the SSM parameter named in `TELEGRAM_BOT_API_KEY_PARAM` (Lambda). Whitespace is stripped (a trailing `\r` from a Windows `.env` once broke it).
2. **Validate the configuration** (`check_config`): token present, `STORAGE_BACKEND` valid. Problems raise `ConfigError`.
3. **Build the storage** (`make_storage`): DynamoDB by default (`JsonStorage` locally). With `DYNAMODB_CREATE_TABLE=false` (Lambda) it does *not* try to create the table, because CDK owns it. `storage.check()` verifies the table is reachable (`DescribeTable`).
4. **Fetch free games from Epic first**, before touching Telegram. If Epic fails, the pending Telegram updates stay unacknowledged and are processed on the next run.
5. **Collect chats** (`TelegramClient.collect_chats`): reads pending Telegram updates. Any message to the bot, or the bot being added to a group, registers that chat; being removed unregisters it. A group upgraded to a supergroup changes its id and is migrated.
6. **Announce** (`run_check`):
   - A chat registered in *this* run gets all currently free games (even already announced ones).
   - Every unseen game (same game id + promotion start) is sent to all other chats.
   - A game is saved as announced only if at least one chat received it, or if no chat was registered. If every send failed it is retried on the next run.
   - A chat answering HTTP 403 (bot blocked or kicked) is removed.
7. **Exit.** Errors raised by `run()` make Lambda mark the invocation as failed (visible in logs and metrics). Async retries are turned off: the next scheduled run is the retry.

### State in DynamoDB

One table, string keys `pk` (partition) and `sk` (sort):

| Item | `pk` | `sk` | Other attributes |
| --- | --- | --- | --- |
| Registered chat | `CHAT` | the Telegram chat id | none |
| Announced game | `GAME` | `<epic game id>#<promotion start>` | namespace, title, url, original price (empty if Epic lists it as 0), start, end |

Registering a chat uses a conditional write (`attribute_not_exists`), so it is atomic.

## 4. Requirements

### To deploy by hand from your machine

| Requirement | Why | Notes |
| --- | --- | --- |
| An AWS account + credentials | Everything lives there | Here: `aws login` (browser sign-in, short-lived session that expires and must be repeated) |
| AWS CLI v2 | Create the SSM parameter, budget, access key; inspect | |
| Node.js 22 | The CDK CLI and the CDK Python library (jsii) run on Node | CDK tests are skipped without Node |
| `uv` | Python environment, dependency export for the zip | Python 3.13 |
| A Telegram bot token | From @BotFather | Stored in SSM, and in `.env` for local runs |
| A default region | `eu-north-1` here | `aws configure get region` |

### To deploy through GitHub Actions

- A GitHub repository (here `TomeuRamis/free-games-notify`) with the deploy workflow.
- Repository secrets `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` (the deploy user's key).
- Optional repository variable `AWS_REGION` (default `eu-north-1`).

### AWS permissions you need as the person deploying

Enough to run `cdk bootstrap` and `cdk deploy` (CloudFormation, IAM, S3, SSM, Lambda, DynamoDB, EventBridge, Logs). Here the account's sign-in role has full access, but an **organization policy (SCP)** still denies some actions regardless (section 12).

## 5. The infrastructure (CDK stack)

Defined in `infra/stack.py` (`FreeGamesStack`), assembled in `infra/app.py`.

### DynamoDB table
- Keys `pk`/`sk`, both strings.
- **Provisioned capacity, 1 read + 1 write unit.** This was chosen on purpose: the always-free tier covers 25 provisioned units, but on-demand billing has no free allowance (it would cost fractions of a cent, but not zero).
- `RemovalPolicy.DESTROY`: deleting the stack deletes the table and its data (fine for a test project, see risks).

### Lambda function
- Python 3.13, x86_64, 256 MB, 15 min timeout (a run takes seconds; the margin is for messaging up to 500 chats), **not in a VPC** (a VPC would need a NAT gateway for internet access, about $32/month).
- Environment: `STORAGE_BACKEND=dynamodb`, `DYNAMODB_TABLE=<table name>`, `DYNAMODB_CREATE_TABLE=false`, `TELEGRAM_BOT_API_KEY_PARAM=/free-games-notify/telegram-bot-token`. `AWS_REGION` is set by Lambda itself.
- `retry_attempts=0`: a failed run is not retried automatically.
- Function role (least privilege):
  - DynamoDB: `DescribeTable`, `GetItem`, `PutItem`, `DeleteItem`, `Query`, only on this table. No `CreateTable`, no `Scan`.
  - SSM: `GetParameter`, only on the token parameter. (Decryption uses the default AWS-managed key `aws/ssm`, which the role may use through the SSM service.)

### Schedule
`events.Rule` with `rate(6 hours)`. The first run happens when the rule is created and then every 6 hours (here at about :10 past 03, 09, 15, 21 UTC). Six hours is a deliberate choice: Telegram keeps unread updates for 24 hours, so a few missed runs do not lose chats.

### Logs
A log group with 14-day retention (otherwise logs are kept forever and would eventually cost money).

### Failure alarm
A CloudWatch alarm on the function's `Errors` metric publishes to an SNS topic when a run fails. To get an email, subscribe once with the `AlarmTopicArn` output, then click the link in the confirmation email:

```bash
aws sns subscribe --topic-arn <AlarmTopicArn output> --protocol email --notification-endpoint you@example.com
```

It does not notice runs that never start (e.g. a disabled schedule).

### What is intentionally *not* in the stack
- **The alarm's email subscription**: it would put a personal address in the repository.
- **The bot token parameter**: CloudFormation cannot create SecureString parameters.
- **The budget**: CloudFormation does not offer the budget resource in `eu-north-1`.
- **The deploy user's access key**: it would end up in plain text in the template.

## 6. How the code is packaged

The Lambda is a **zip package**, not a container image. There is no ECR repository, no Docker, and nothing to pay for storage.

`infra/bundling.py` builds the zip at synth time with `uv` (no Docker):

1. `uv export --frozen --no-dev --no-default-groups ...` writes the locked **runtime** dependencies (exact versions from `uv.lock`).
2. `uv pip install --target <dir> --python-platform x86_64-manylinux2014 --python-version 3.13` installs them for **Lambda's platform** (Linux x86_64), even if you build on another OS. `--require-hashes` checks every file against `uv.lock`, and `--only-binary :all:` refuses packages that would run a build script.
3. The `src/*.py` modules are copied next to them.
4. A guard fails the build if the result exceeds Lambda's 250 MB unzipped limit (it is about 39 MB).

The asset hash (what decides whether a new zip is uploaded) covers `src/*.py`, `uv.lock` and `bundling.py`. Changing only docs does not trigger a new upload.

`--no-default-groups` matters: the `infra` dependency group (CDK itself, 240 MB) is a *default* group, and without this flag it is exported into the zip and Lambda rejects it. That happened once (section 12).

## 7. First-time setup, step by step

These are the steps that were actually performed, in order. Replace `<owner>/<repo>` and the email.

### 7.1 Sign in and check the account

```bash
aws login                                   # opens a browser; the session expires after a while
aws sts get-caller-identity                 # confirms who you are
aws configure get region                    # expect eu-north-1
```

### 7.2 Store the bot token in SSM (once)

```bash
grep '^TELEGRAM_BOT_API_KEY=' .env | cut -d= -f2- | tr -d '\r\n' |
  aws ssm put-parameter --name /free-games-notify/telegram-bot-token \
    --type SecureString --value file:///dev/stdin
```

The token goes through stdin so it is never a command-line argument (visible in the process list and the shell history). `tr` removes the line ending, including the carriage return of a Windows `.env`. The code also strips whitespace, so a stray one is harmless now.

### 7.3 Bootstrap CDK (once per account and region)

```bash
cd infra
npx aws-cdk@2 bootstrap
```

This creates the `CDKToolkit` stack: an S3 bucket for uploaded assets (the zip), an ECR repository (unused, no cost while empty) and several IAM roles that `cdk deploy` assumes (deploy role, file-publishing role, lookup role, CloudFormation execution role). The execution role has **AdministratorAccess** by default; section 7.8 restricts it.

### 7.4 Deploy the app stack

```bash
uv sync                                     # installs the app, dev tools and the CDK libraries
cd infra
npx aws-cdk@2 deploy FreeGamesNotify --require-approval never
```

CDK synthesizes the template (running the bundling), uploads the zip and template to the bootstrap bucket, and has CloudFormation create the table, function, role, rule and log group. Outputs: the function name and table name.

### 7.5 Try it once by hand

```bash
aws lambda invoke --function-name <FunctionName output> --cli-binary-format raw-in-base64-out \
  --log-type Tail out.json
aws dynamodb scan --table-name <TableName output>
```

First write a message to the bot (or add it to a group) so there is a chat to register. A successful run saves the current free game and registers that chat.

### 7.6 Budget alert (CLI, not CDK)

```bash
aws budgets create-budget --account-id "$(aws sts get-caller-identity --query Account --output text)" \
  --budget '{"BudgetName":"free-games-notify-monthly","BudgetLimit":{"Amount":"1","Unit":"USD"},"TimeUnit":"MONTHLY","BudgetType":"COST"}' \
  --notifications-with-subscribers '[{"Notification":{"NotificationType":"ACTUAL","ComparisonOperator":"GREATER_THAN","Threshold":80,"ThresholdType":"PERCENTAGE"},"Subscribers":[{"SubscriptionType":"EMAIL","Address":"you@example.com"}]}]'
```

It **alerts** at 80% of $1 actual spend; it does not stop anything.

### 7.7 The deploy user and the GitHub secrets (for the pipeline)

```bash
cd infra
npx aws-cdk@2 deploy FreeGamesNotifyDeployUser -c deploy_user=true
aws iam create-access-key --user-name <UserName output>     # prints the secret once
```

Then, in GitHub: *Settings → Secrets and variables → Actions*, add `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`.

OIDC (keyless login from GitHub) was tried first and is blocked in this account (section 12).

### 7.8 Restrict what a deployment can do

Without this step, anyone holding the deploy keys is effectively an administrator. Two policies in `infra/policies/` prevent it:

- `lambda-boundary.json` (permissions boundary): the most the function role can ever do, whatever a deployment grants it. **It must exist before the app stack is deployed**, because the stack refers to it by name.
- `cfn-execution.json`: replaces AdministratorAccess on the CloudFormation execution role. It only covers resources named `FreeGamesNotify-*`, and only allows roles that carry the boundary.

With administrator credentials, from `infra/`:

```bash
# 1. Create both policies
aws iam create-policy --policy-name free-games-notify-boundary \
  --policy-document file://policies/lambda-boundary.json
aws iam create-policy --policy-name free-games-notify-cfn-execution \
  --policy-document file://policies/cfn-execution.json

# 2. Update the deploy user and the app stack
npx aws-cdk@2 deploy FreeGamesNotifyDeployUser -c deploy_user=true
npx aws-cdk@2 deploy FreeGamesNotify

# 3. Swap AdministratorAccess for the restricted policy
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
npx aws-cdk@2 bootstrap \
  --cloudformation-execution-policies "arn:aws:iam::$ACCOUNT:policy/free-games-notify-cfn-execution"
```

Then run the Deploy workflow by hand to check it. The bootstrap is shared by the whole account and region: do not do step 3 if other CDK apps are deployed there. To undo it, repeat step 3 with `arn:aws:iam::aws:policy/AdministratorAccess`; that is also needed temporarily to change `FreeGamesNotifyDeployUser` later, or to add a kind of resource the policy does not cover (better: extend the policy with `aws iam create-policy-version --set-as-default`).

## 8. The deployment pipeline (GitHub Actions)

Two workflows in `.github/workflows/`.

### `ci.yml` (checks)
Runs on pushes to any branch **except `main`**, on pull requests, and when called by another workflow. Steps: install uv and Node, `uv sync --locked`, `ruff check`, `ruff format --check`, `pyright`, `pytest`. Needs no AWS access and no secrets.

### `deploy.yml` (deploy)
- **Trigger:** a push to `main` that changes `src/**`, `infra/**`, `pyproject.toml`, `uv.lock` or the workflow itself; or a manual run (*Actions → Deploy → Run workflow*). README-only changes do not deploy.
- **Job `ci`:** calls `ci.yml` (so `main` is checked exactly once, here).
- **Job `deploy`** (only if `ci` passed): checkout, uv, Node, `uv sync --locked`, `cdk synth` (builds the zip and the template), log in with `aws-actions/configure-aws-credentials` using the two secrets, then `cdk deploy --app cdk.out`, which uploads what was already built. Dependencies are downloaded before the login, so they never run next to the AWS credentials.
- **Account ID masked:** `mask-aws-account-id: true` hides the AWS account ID in the logs (it is part of the `AlarmTopicArn` output), because the logs of a public repository are public.
- **Pinned tools:** actions by commit SHA; the CDK CLI (`CDK` in `deploy.yml`) and uv by exact version. Dependabot (`.github/dependabot.yml`) proposes updates for the actions, the Python packages and the Docker image; bump the CDK CLI and uv by hand.
- **`concurrency: deploy`, no cancel:** two deployments never run in parallel, and a running one is never interrupted halfway.
- Permissions of the workflow token: `contents: read` only.

### What the deploy login can do
The deploy user has **one** permission: `sts:AssumeRole` on the CDK deploy and file-publishing roles of this region. CloudFormation then does the real work with the execution role, which section 7.8 limits to this app's resources. (`cdk` may warn that it cannot assume the lookup role; the deployment does not need it.)

## 9. Operating it

| Task | Command |
| --- | --- |
| Run a check now | `aws lambda invoke --function-name <name> --cli-binary-format raw-in-base64-out --log-type Tail out.json` |
| Read logs | `aws logs tail "$(aws lambda get-function-configuration --function-name <name> --query LoggingConfig.LogGroup --output text)" --since 1d` (the log group has a CDK-generated name, not `/aws/lambda/<name>`) |
| See state | `aws dynamodb scan --table-name <table>` |
| Force a re-announcement | Delete the `GAME` item for a game in DynamoDB, then invoke |
| See what a deploy would change | `cd infra && npx aws-cdk@2 diff FreeGamesNotify` |
| Check the template without AWS | `cd infra && npx aws-cdk@2 synth` |
| Run the tests | `uv run pytest` (infra tests need Node on the PATH, otherwise they are skipped) |
| Rotate the deploy key | `aws iam create-access-key`, update the two GitHub secrets, then `aws iam delete-access-key --access-key-id <old>` |
| Change the token | The command of section 7.2 plus `--overwrite` (takes effect on the next run) |
| Remove the app | `cd infra && npx aws-cdk@2 destroy FreeGamesNotify` (deletes the table and its data) |

Local alternatives that need no AWS: `STORAGE_BACKEND=json`, or `docker compose -f docker-compose.local.yml run --rm bot` (DynamoDB Local container). `docker-compose.yml` is the older host-cron variant.

## 10. Cost

Everything is designed to be free at this scale (a handful of runs per day).

| Service | Why it is free here |
| --- | --- |
| Lambda | 4 runs/day, ~20 s each, 256 MB: far below the always-free allowance (1M requests, 400,000 GB-seconds per month) |
| EventBridge rule | Scheduled rule: no charge at this volume |
| DynamoDB | Provisioned 1/1 units inside the always-free 25 units; storage a few KB (always-free 25 GB) |
| SSM Parameter Store | Standard parameter, default AWS-managed key: free |
| CloudWatch Logs | Under the 5 GB free ingestion; 14-day retention |
| S3 (CDK bootstrap bucket) | Each deploy adds a ~15 MB zip; old versions pile up slowly. Cents per month at most |
| ECR | Created by bootstrap, left empty |
| CloudWatch alarm, SNS | One alarm (always-free 10); a few emails (always-free 1,000 per month) |
| Budgets | The first two budgets are free |

Not used on purpose (they would cost money): VPC/NAT gateway, Secrets Manager ($0.40/secret/month), container images in ECR (free only 12 months), on-demand DynamoDB.

Caveat: the free-tier rules depend on your account type; newer accounts can be on a credits-based plan. The always-free items above stay free either way. The budget alert exists to catch surprises, but it only emails you.

## 11. Security model and risks

### What protects you
- **No secrets in the repository.** The bot token is in SSM and `.env` (git-ignored); AWS keys are only in GitHub secrets.
- **Least-privilege function role** (specific table, specific parameter, no `CreateTable`, no `Scan`).
- **Not in a VPC**, no inbound network access: nothing can call the function except EventBridge and IAM-authorized invokers.
- **Pull requests from forks do not get secrets** (GitHub's default), and `deploy.yml` only runs on pushes to `main`.
- Dependencies are **locked** (`uv.lock`, `--frozen`) and the zip is built from those exact files (hashes are checked).

### Risk register

| # | Risk | Impact | Today | Mitigation / what to do |
| --- | --- | --- | --- | --- |
| 1 | **Deploy user keys are long-lived** and stored in GitHub | A leak lets someone use them until you delete them | Open | Rotate regularly; delete them if the repo or GitHub account is compromised; use OIDC if the organization policy ever allows it |
| 2 | **The deploy keys can change this app** | Anyone with those keys, or who can push a workflow to any branch, can replace the code, read the bot token or delete the table | Reduced: section 7.8 is done (2026-12-29) | Pass the restricted policy on every `cdk bootstrap` (section 7.8); protect `main` (needs a public repo or a paid GitHub plan), keep the repo's write access small |
| 3 | **Anyone who can push to `main` deploys to AWS** | Same as above, through the pipeline | Open | Branch protection and required review on `main` |
| 4 | **Third-party tools in the pipeline** | A malicious upstream release would run in the pipeline | Mitigated: exact versions, action commit SHAs, hash-checked dependencies, no downloads of Python packages after the AWS login | Review Dependabot PRs before merging; bump the CDK CLI and uv by hand |
| 5 | **`cdk destroy` / stack deletion deletes the table and its data** (`RemovalPolicy.DESTROY`) | Registered chats and announced-games history lost; everyone gets the current games again | Accepted for a test project | Switch to `RETAIN` and enable point-in-time recovery for anything you care about |
| 6 | **Failures are only noticed if someone is subscribed** to the alarm topic; runs that never start raise no alarm | The bot stops announcing games unnoticed | Mitigated by the failure alarm (section 5) | Subscribe an email; a dead-man's-switch ping would cover missing runs |
| 7 | **The Epic integration is unofficial** (`epicstore-api`, uses cloudscraper) and slow (~20 s) | Epic can change the API or block requests; a slow response could use up the function timeout | Open | Clear logs when Epic fails, tolerate one malformed entry, subscribe to the alarm from #6 |
| 8 | **Parsing failure kills the whole run** (one malformed entry from Epic) | No announcements until fixed | Open | Skip bad entries and log them |
| 9 | **Delivery guarantee is "at least once per run, best effort per chat"** | If some chats fail while others succeed the game is saved and the failed chats miss it; concurrent runs (a manual invoke during a scheduled run) can double-announce | Accepted | Reserved concurrency of 1 on the function; per-chat delivery tracking if it matters |
| 10 | **A new chat whose greeting fails is still registered**, so it is not greeted again | That chat misses the current games until the next new one | Accepted | Rare; could track "greeted" state per chat |
| 11 | **Telegram keeps unread updates for 24 h only** | If runs fail for over a day, chats that wrote to the bot meanwhile are never registered | Mitigated by the 6 h schedule | Alarm (#6) so failures are noticed within hours |
| 12 | **The bot token is readable by the function role and by anyone with SSM decrypt access in the account** | Token theft lets someone control the bot | Accepted (the token is redacted from Telegram errors, so log readers do not get it) | Rotate with BotFather if it leaks; keep account access narrow |
| 13 | **Provisioned 1/1 capacity can throttle** under bursts | Slow or failed writes | Very low at this volume | Increase units, or move to on-demand (costs fractions of a cent) |
| 14 | **The budget alert is not a limit** and is created outside the IaC | You can still be billed beyond $1; the budget is not recreated by a redeploy | Accepted | Check the bill monthly; consider a billing alarm or an SCP/organization-level limit |
| 15 | **Making the repo public**: git history contains a real Telegram user id (early commits) and there is no `LICENSE` | Personal data exposure; unclear reuse terms | Open (before going public) | Rewrite history or publish a fresh repo; add a license |
| 16 | **Account-wide side effects of bootstrap**: bucket and roles live on after the app is deleted | Leftover resources | Cosmetic | `CDKToolkit` can be deleted if you stop using CDK in the account/region |
| 17 | **A stack stuck in `ROLLBACK_COMPLETE`** after a failed first creation | Cannot update it | Handled automatically by `cdk deploy` (deletes and recreates) | |
| 18 | **The bot is public: anyone can register chats** | Mass registrations could fill the places, delay messages or use up the DynamoDB write capacity | Mitigated: at most 500 chats and 250 groups, private chats are messaged first, known chats cost no writes, updates per run are bounded | If the limit is reached by real users raise `MAX_CHATS` (`src/telegram_bot.py`), keeping games × chats × 0.2 s under the 15 min timeout |

Items 1–3 are the ones that matter most: **protect `main`**, and treat the deploy key as an administrator credential.

## 12. Things that went wrong while building it

Useful as a map of this account's constraints.

| What happened | Cause | Fix |
| --- | --- | --- |
| `Unrecognized resource types: [AWS::Budgets::Budget]` | CloudFormation does not offer budgets in `eu-north-1` | Budget created with the AWS CLI instead |
| `cdk bootstrap` in `us-east-1` denied | An organization **service control policy (SCP)** denies that region | Everything stays in `eu-north-1` |
| `Unzipped size must be smaller than 262144000 bytes` | `uv export` included the CDK libraries (default dependency group): 283 MB | `--no-default-groups`; size guard at synth; hash includes `bundling.py` so the bad cached asset was not reused |
| `ValueError: Token must not contain spaces` | The token copied from a CRLF `.env` ended with `\r` | Code strips whitespace from the token |
| pyright ran out of memory | It was scanning `infra/cdk.out` (bundled dependencies) | `cdk.out` excluded in the pyright config |
| `iam:CreateOpenIDConnectProvider` denied by SCP | The organization forbids OIDC providers | IAM user with access keys instead |
| Tests broke after `aws login` | `aws login` credentials need `botocore[crt]`; tests picked up the real profile | Tests use fake credentials and ignore the real AWS config |
| First Lambda invoke failed (session) | Short-lived `aws login` sessions expire | Sign in again |

## 13. Not verified / known gaps

- **A real "new game" announcement from the scheduled Lambda has not been observed yet.** Scheduled runs without errors were; the next free game change is expected on a Thursday around 16:00 UTC (next one after 2026-11-19: 2026-11-26), announced at the next run (within 6 hours).
- The announcement path was verified locally and by unit tests; on AWS the greeting to a newly registered chat was sent on the manual invoke.
- The pipeline's *first* deploy worked; failure paths (CI failing, deploy failing halfway) have not been exercised.
- No dashboard, and no alert for runs that never start (risk 6).
- Epic error handling and malformed-entry tolerance are still to do (risks 7 and 8).
- No `LICENSE` and the git history still contains a Telegram user id.

## 14. Glossary

- **CDK (Cloud Development Kit):** write infrastructure as Python code; it generates a CloudFormation template.
- **CloudFormation:** AWS's service that creates and updates resources from a template; a *stack* is one deployed template.
- **Synth:** CDK turning your code into the template (and building the Lambda zip).
- **Bootstrap:** one-time setup of the roles and bucket CDK needs in an account and region.
- **SCP (service control policy):** organization-level rules that can deny actions even to administrators of an account.
- **OIDC:** letting GitHub prove who it is to AWS without stored keys; blocked here.
- **SSM Parameter Store:** simple key/value store; a *SecureString* is encrypted.
- **EventBridge rule:** the scheduler that triggers the function.
- **Provisioned vs on-demand (DynamoDB):** fixed read/write units you reserve (free up to 25) vs pay per request.
- **Always-free tier:** allowances that never expire, unlike the 12-month free tier.
