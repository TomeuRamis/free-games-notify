import os

from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_API_KEY = os.getenv("TELEGRAM_BOT_API_KEY", "")
DATA_DIR = os.getenv("DATA_DIR", "data")
