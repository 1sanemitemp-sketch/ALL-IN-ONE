"""Configuration loaded from environment variables."""
import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional on Railway
    pass

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
_owner_raw = os.getenv("OWNER_ID", "").strip()
MONGO_URI = os.getenv("MONGO_URI", "").strip() or None
DB_NAME = os.getenv("DB_NAME", "allinonebot").strip() or "allinonebot"
BOT_NAME = os.getenv("BOT_NAME", "All In One Bot").strip() or "All In One Bot"
CONTACT_URL = os.getenv("CONTACT_URL", "https://t.me/abbacalling420").strip()

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Add it in Railway -> Variables.")

try:
    OWNER_ID = int(_owner_raw)
except ValueError:
    raise RuntimeError("OWNER_ID is missing or invalid. It must be a numeric Telegram user ID.")
