import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Default is <repo>/data regardless of the current working directory.
TELEGRAM_BOT_API_KEY = os.getenv("TELEGRAM_BOT_API_KEY", "")
DATA_DIR = os.getenv("DATA_DIR", str(Path(__file__).resolve().parent.parent / "data"))
