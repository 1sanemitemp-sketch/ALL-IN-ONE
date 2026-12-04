"""Default documents for users and channels."""
import time

ALL_KINDS = ["video", "photo", "document", "audio", "animation", "text"]


def new_user(user_id, first_name, username):
    now = int(time.time())
    return {
        "user_id": user_id,
        "first_name": first_name or "",
        "username": username or "",
        "username_lower": (username or "").lower(),
        "joined": now,
        "last_seen": now,
        "banned": False,
        "ban_reason": "",
        "muted_until": 0,
        "blocked": False,
    }


def new_channel(chat_id, title, username, owner_id):
    return {
        "chat_id": chat_id,
        "title": title or str(chat_id),
        "username": username or "",
        "owner_id": owner_id,
        "added": int(time.time()),
        "swap_enabled": True,
        "swap_rules": [],
        "types": list(ALL_KINDS),
    }
