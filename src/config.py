import os
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv


class ConfigError(Exception):
    """The configuration is invalid or a configured secret cannot be read."""


load_dotenv()

# "dynamodb" (default) or "json" (local files in DATA_DIR).
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "dynamodb").lower()
DYNAMODB_TABLE = os.getenv("DYNAMODB_TABLE", "free-games-notify")
# Optional: region (else the standard AWS config) and a custom endpoint
# (e.g. DynamoDB Local).
AWS_REGION = os.getenv("AWS_REGION") or None
# Create the DynamoDB table on startup if missing (disable when IaC owns the table).
DYNAMODB_CREATE_TABLE = os.getenv("DYNAMODB_CREATE_TABLE", "true").lower() not in (
    "0",
    "false",
    "no",
)
DYNAMODB_ENDPOINT_URL = os.getenv("DYNAMODB_ENDPOINT_URL") or None

# JSON backend only. Default is <repo>/data regardless of the current working directory.
TELEGRAM_BOT_API_KEY = os.getenv("TELEGRAM_BOT_API_KEY", "")
# Alternative to the key itself: name of an SSM SecureString parameter holding it.
TELEGRAM_BOT_API_KEY_PARAM = os.getenv("TELEGRAM_BOT_API_KEY_PARAM") or None
DATA_DIR = os.getenv("DATA_DIR", str(Path(__file__).resolve().parent.parent / "data"))


def get_ssm_parameter(name: str, region: str | None = None) -> str:
    """Return the decrypted value of an SSM parameter.

    Raises:
        ConfigError: if the parameter cannot be read (missing, no permission,
            no credentials...).
    """
    try:
        client = boto3.client("ssm", region_name=region)
        response = client.get_parameter(Name=name, WithDecryption=True)
    except (ClientError, BotoCoreError) as e:
        raise ConfigError(f"Cannot read SSM parameter {name!r}: {e}") from e
    return response["Parameter"]["Value"]
