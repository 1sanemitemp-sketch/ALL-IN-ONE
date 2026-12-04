"""MongoDB backend (motor). Used when MONGO_URI is set."""
import time

from motor.motor_asyncio import AsyncIOMotorClient

from bot.database.models import new_channel, new_user


def _clean(doc):
    if doc is not None:
        doc.pop("_id", None)
    return doc


def _flt_query(flt):
    if flt == "banned":
        return {"banned": True}
    if flt == "muted":
        return {"muted_until": {"$gt": time.time()}}
    return {}


class MongoDB:
    name = "mongodb"

    def __init__(self, uri, db_name):
        self._client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=8000)
        self._db = self._client[db_name]
        self._users = self._db["users"]
        self._channels = self._db["channels"]

    async def setup(self):
        await self._client.admin.command("ping")
        await self._users.create_index("username_lower")
        await self._channels.create_index("owner_id")

    # ------------------------------------------------------------ users
    async def upsert_user(self, user_id, first_name, username):
        existing = await self._users.find_one({"_id": user_id})
        if existing is None:
            doc = new_user(user_id, first_name, username)
            await self._users.insert_one({"_id": user_id, **doc})
            return doc, True
        changes = {
            "first_name": first_name or "",
            "username": username or "",
            "username_lower": (username or "").lower(),
            "last_seen": int(time.time()),
            "blocked": False,
        }
        await self._users.update_one({"_id": user_id}, {"$set": changes})
        existing.update(changes)
        return _clean(existing), False

    async def get_user(self, user_id):
        return _clean(await self._users.find_one({"_id": user_id}))

    async def find_user_by_username(self, username):
        return _clean(await self._users.find_one({"username_lower": username.lstrip("@").lower()}))

    async def update_user(self, user_id, **fields):
        result = await self._users.update_one({"_id": user_id}, {"$set": fields})
        return result.matched_count > 0

    async def list_users(self, flt="all", skip=0, limit=8):
        cursor = self._users.find(_flt_query(flt)).sort("joined", -1).skip(skip).limit(limit)
        return [_clean(d) for d in await cursor.to_list(length=limit)]

    async def count_users(self, flt="all"):
        return await self._users.count_documents(_flt_query(flt))

    async def broadcast_ids(self):
        cursor = self._users.find({"banned": False, "blocked": False}, {"_id": 1})
        return [d["_id"] async for d in cursor]

    async def stats(self):
        now = time.time()
        return {
            "users": await self._users.count_documents({}),
            "active_24h": await self._users.count_documents({"last_seen": {"$gt": now - 86400}}),
            "new_24h": await self._users.count_documents({"joined": {"$gt": now - 86400}}),
            "banned": await self._users.count_documents({"banned": True}),
            "muted": await self._users.count_documents({"muted_until": {"$gt": now}}),
            "blocked": await self._users.count_documents({"blocked": True}),
            "channels": await self._channels.count_documents({}),
            "swap_active": await self._channels.count_documents(
                {"swap_enabled": True, "swap_rules.0": {"$exists": True}}
            ),
        }

    # --------------------------------------------------------- channels
    async def upsert_channel(self, chat_id, title, username, owner_id, set_owner=True):
        existing = await self._channels.find_one({"_id": chat_id})
        if existing is None:
            doc = new_channel(chat_id, title, username, owner_id)
            await self._channels.insert_one({"_id": chat_id, **doc})
            return doc
        changes = {"title": title or existing["title"], "username": username or ""}
        if set_owner:
            changes["owner_id"] = owner_id
        await self._channels.update_one({"_id": chat_id}, {"$set": changes})
        existing.update(changes)
        return _clean(existing)

    async def get_channel(self, chat_id):
        return _clean(await self._channels.find_one({"_id": chat_id}))

    async def update_channel(self, chat_id, **fields):
        result = await self._channels.update_one({"_id": chat_id}, {"$set": fields})
        return result.matched_count > 0

    async def delete_channel(self, chat_id):
        result = await self._channels.delete_one({"_id": chat_id})
        return result.deleted_count > 0

    async def channels_of(self, owner_id):
        cursor = self._channels.find({"owner_id": owner_id}).sort("added", 1)
        return [_clean(d) for d in await cursor.to_list(length=200)]

    async def list_channels(self, skip=0, limit=8):
        cursor = self._channels.find({}).sort("added", -1).skip(skip).limit(limit)
        return [_clean(d) for d in await cursor.to_list(length=limit)]

    async def count_channels(self):
        return await self._channels.count_documents({})
