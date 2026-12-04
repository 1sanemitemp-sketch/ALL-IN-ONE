"""Shared helpers."""
import html
import re
import time
from datetime import datetime, timezone

from telegram import LinkPreviewOptions
from telegram.constants import ParseMode
from telegram.error import BadRequest

from bot import config
from bot.database import db

PERMANENT_UNTIL = 4102444800  # year 2100
FOREVER = -1

_DURATION_RE = re.compile(r"^(\d+)\s*([smhdw])$", re.I)
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=False)


def user_link(user_id, name=None) -> str:
    label = esc(name) if name else str(user_id)
    return f'<a href="tg://user?id={user_id}">{label}</a>'


def fmt_ts(ts) -> str:
    if not ts:
        return "-"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%d %b %Y, %H:%M UTC")


def fmt_until(ts) -> str:
    return "permanently" if ts >= PERMANENT_UNTIL else "until " + fmt_ts(ts)


def parse_duration(text: str):
    """Return seconds, FOREVER, or None if invalid."""
    value = (text or "").strip().lower()
    if value in ("perm", "permanent", "forever", "inf"):
        return FOREVER
    match = _DURATION_RE.match(value)
    if not match:
        return None
    seconds = int(match.group(1)) * _UNITS[match.group(2).lower()]
    return seconds if seconds > 0 else None


def mute_until(seconds: int) -> int:
    return PERMANENT_UNTIL if seconds == FOREVER else int(time.time()) + seconds


def user_status(user: dict) -> str:
    if user.get("banned"):
        return "🚫 Banned"
    if user.get("muted_until", 0) > time.time():
        return "🔇 Muted " + fmt_until(user["muted_until"])
    return "✅ Active"


def display_name(user: dict) -> str:
    return user.get("first_name") or user.get("username") or str(user.get("user_id"))


async def get_manageable(user_id: int, chat_id: int):
    """Return the channel if this user may manage it (its owner, or the bot owner)."""
    channel = await db.get_channel(chat_id)
    if not channel:
        return None
    if channel["owner_id"] == user_id or user_id == config.OWNER_ID:
        return channel
    return None


async def safe_edit(query, text, markup=None):
    """Edit a callback message, ignoring 'message is not modified'."""
    try:
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=markup,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            raise
