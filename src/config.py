import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# "dynamodb" (default) or "json" (local files in DATA_DIR).
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "dynamodb").lower()
DYNAMODB_TABLE = os.getenv("DYNAMODB_TABLE", "free-games-notify")
# Optional: region (else the standard AWS config) and a custom endpoint
# (e.g. DynamoDB Local).
AWS_REGION = os.getenv("AWS_REGION") or None
DYNAMODB_ENDPOINT_URL = os.getenv("DYNAMODB_ENDPOINT_URL") or None

# JSON backend only. Default is <repo>/data regardless of the current working directory.
TELEGRAM_BOT_API_KEY = os.getenv("TELEGRAM_BOT_API_KEY", "")
DATA_DIR = os.getenv("DATA_DIR", str(Path(__file__).resolve().parent.parent / "data"))
