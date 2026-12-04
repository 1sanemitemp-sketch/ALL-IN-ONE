"""In-memory backend. Used when MONGO_URI is not set (data is lost on restart)."""
import copy
import time

from bot.database.models import new_channel, new_user


class MemoryDB:
    name = "memory"

    def __init__(self):
        self._users = {}
        self._channels = {}

    async def setup(self):
        return None

    # ------------------------------------------------------------ users
    async def upsert_user(self, user_id, first_name, username):
        user = self._users.get(user_id)
        if user is None:
            user = new_user(user_id, first_name, username)
            self._users[user_id] = user
            return dict(user), True
        user.update(
            first_name=first_name or "",
            username=username or "",
            username_lower=(username or "").lower(),
            last_seen=int(time.time()),
            blocked=False,
        )
        return dict(user), False

    async def get_user(self, user_id):
        user = self._users.get(user_id)
        return dict(user) if user else None

    async def find_user_by_username(self, username):
        wanted = username.lstrip("@").lower()
        for user in self._users.values():
            if user["username_lower"] == wanted:
                return dict(user)
        return None

    async def update_user(self, user_id, **fields):
        user = self._users.get(user_id)
        if not user:
            return False
        user.update(fields)
        return True

    def _filtered(self, flt):
        now = time.time()
        users = list(self._users.values())
        if flt == "banned":
            users = [u for u in users if u["banned"]]
        elif flt == "muted":
            users = [u for u in users if u["muted_until"] > now]
        return sorted(users, key=lambda u: u["joined"], reverse=True)

    async def list_users(self, flt="all", skip=0, limit=8):
        return [dict(u) for u in self._filtered(flt)[skip : skip + limit]]

    async def count_users(self, flt="all"):
        return len(self._filtered(flt))

    async def broadcast_ids(self):
        return [u["user_id"] for u in self._users.values() if not u["banned"] and not u["blocked"]]

    async def stats(self):
        now = time.time()
        users = list(self._users.values())
        channels = list(self._channels.values())
        return {
            "users": len(users),
            "active_24h": sum(1 for u in users if u["last_seen"] > now - 86400),
            "new_24h": sum(1 for u in users if u["joined"] > now - 86400),
            "banned": sum(1 for u in users if u["banned"]),
            "muted": sum(1 for u in users if u["muted_until"] > now),
            "blocked": sum(1 for u in users if u["blocked"]),
            "channels": len(channels),
            "swap_active": sum(1 for c in channels if c["swap_enabled"] and c["swap_rules"]),
        }

    # --------------------------------------------------------- channels
    async def upsert_channel(self, chat_id, title, username, owner_id, set_owner=True):
        channel = self._channels.get(chat_id)
        if channel is None:
            channel = new_channel(chat_id, title, username, owner_id)
            self._channels[chat_id] = channel
        else:
            channel["title"] = title or channel["title"]
            channel["username"] = username or ""
            if set_owner:
                channel["owner_id"] = owner_id
        return copy.deepcopy(channel)

    async def get_channel(self, chat_id):
        channel = self._channels.get(chat_id)
        return copy.deepcopy(channel) if channel else None

    async def update_channel(self, chat_id, **fields):
        channel = self._channels.get(chat_id)
        if not channel:
            return False
        channel.update(copy.deepcopy(fields))
        return True

    async def delete_channel(self, chat_id):
        return self._channels.pop(chat_id, None) is not None

    async def channels_of(self, owner_id):
        items = [c for c in self._channels.values() if c["owner_id"] == owner_id]
        return [copy.deepcopy(c) for c in sorted(items, key=lambda c: c["added"])]

    async def list_channels(self, skip=0, limit=8):
        items = sorted(self._channels.values(), key=lambda c: c["added"], reverse=True)
        return [copy.deepcopy(c) for c in items[skip : skip + limit]]

    async def count_channels(self):
        return len(self._channels)
