from datetime import datetime, timezone
import time
from typing import List, Optional

import os
from armada.__init__ import async_db, logger

required_channels_collection = async_db["required_channels"]
join_requests_collection = async_db["join_requests"]

# Compatibility aliases for older imports.
channels_collection = required_channels_collection
pending_requests_collection = join_requests_collection


def _active_channels_query() -> dict:
    return {
        "$or": [
            {"active": True},
            {"active": {"$exists": False}, "enabled": True},
        ]
    }


_INDEX_READY = False
_INVITE_CACHE_INDEX_READY = False


async def ensure_indexes() -> None:
    global _INDEX_READY
    if _INDEX_READY:
        return
    await channels_collection.create_index("channel_id", unique=True)
    await channels_collection.create_index("position", unique=True, sparse=True)
    await channels_collection.create_index([("active", 1), ("position", 1)])
    await pending_requests_collection.create_index([("user_id", 1), ("channel_id", 1)], unique=True)
    await pending_requests_collection.create_index("created_at")
    _INDEX_READY = True


async def get_max_position() -> int:
    doc = await channels_collection.find_one({}, sort=[("position", -1)], projection={"position": 1, "_id": 0})
    if not doc:
        return 0
    return int(doc.get("position", 0) or 0)


def _normalize_doc(doc: dict | None) -> dict:
    if not doc:
        return {}
    result = dict(doc)
    result.setdefault("channel_title", result.get("title", ""))
    result.setdefault("channel_username", result.get("username", ""))
    result.setdefault("title", result.get("channel_title", ""))
    result.setdefault("username", result.get("channel_username", ""))
    result.setdefault("active", result.get("enabled", True))
    result.setdefault("enabled", result.get("active", True))
    return result


async def list_channels(limit: int = 50, skip: int = 0) -> List[dict]:
    await ensure_indexes()
    cursor = channels_collection.find(_active_channels_query(), {"_id": 0}).sort("position", 1).skip(int(skip)).limit(int(limit))
    return [_normalize_doc(doc) async for doc in cursor]


async def get_all_channels() -> List[dict]:
    await ensure_indexes()
    cursor = channels_collection.find(_active_channels_query(), {"_id": 0}).sort("position", 1)
    return [_normalize_doc(doc) async for doc in cursor]


async def get_force_sub_channels() -> List[dict]:
    docs = await get_all_channels()
    if docs:
        logger.info(f"Loaded {len(docs)} channels from MongoDB")
        for doc in docs:
            doc["source"] = "mongodb"
        return docs
    
    env_channels = os.getenv("FORCE_SUB_CHANNELS", "").strip()
    if env_channels:
        channel_ids = [cid.strip() for cid in env_channels.split(",") if cid.strip()]
        if channel_ids:
            env_docs = []
            for i, cid in enumerate(channel_ids, start=1):
                try:
                    env_docs.append({
                        "channel_id": int(cid),
                        "title": f"ENV Force Sub {i}",
                        "position": i,
                        "active": True,
                        "enabled": True,
                        "source": "env"
                    })
                except ValueError:
                    logger.warning(f"Invalid channel ID in FORCE_SUB_CHANNELS: {cid}")
            if env_docs:
                logger.info(f"Loaded {len(env_docs)} channels from ENV fallback")
                return env_docs
                
    logger.warning("No force-sub channels configured.")
    return []


async def get_channels_count() -> int:
    await ensure_indexes()
    return await channels_collection.count_documents(_active_channels_query())


async def add_or_update_channel(channel_id: int, title: str | None = None, username: str | None = None) -> dict:
    await ensure_indexes()
    now = datetime.now(timezone.utc)
    channel_id = int(channel_id)
    existing = await channels_collection.find_one({"channel_id": channel_id}, {"_id": 0})
    if existing:
        position = int(existing.get("position", 0) or 0)
    else:
        position = await get_max_position() + 1
    await channels_collection.update_one(
        {"channel_id": channel_id},
        {
            "$set": {
                "channel_id": channel_id,
                "channel_title": str(title or ""),
                "channel_username": str(username or ""),
                "title": str(title or ""),
                "username": str(username or ""),
                "position": int(position),
                "active": True,
                "enabled": True,
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )
    return _normalize_doc(await channels_collection.find_one({"channel_id": channel_id}, {"_id": 0}))


async def update_metadata(channel_id: int, title: str | None, username: str | None) -> bool:
    await ensure_indexes()
    res = await channels_collection.update_one(
        {"channel_id": int(channel_id)},
        {
            "$set": {
                "channel_title": str(title or ""),
                "channel_username": str(username or ""),
                "title": str(title or ""),
                "username": str(username or ""),
                "updated_at": datetime.now(timezone.utc),
            },
        },
        upsert=False,
    )
    return bool(res.modified_count)


async def remove_pending_requests_for_channel(channel_id: int) -> None:
    await ensure_indexes()
    await pending_requests_collection.delete_many({"channel_id": int(channel_id)})


async def remove_channel_by_id(channel_id: int) -> None:
    await ensure_indexes()
    await channels_collection.delete_one({"channel_id": int(channel_id)})
    await remove_pending_requests_for_channel(channel_id)
    await reindex_positions()


async def remove_channel_by_position(position: int) -> None:
    doc = await channels_collection.find_one({"position": int(position)}, {"_id": 0})
    if doc:
        await remove_channel_by_id(doc.get("channel_id"))


async def replace_channel_at_position(position: int, channel_id: int, title: str | None = None, username: str | None = None) -> dict:
    await ensure_indexes()
    now = datetime.now(timezone.utc)
    position = int(position)
    channel_id = int(channel_id)
    existing_same = await channels_collection.find_one({"channel_id": channel_id}, {"_id": 0})
    if existing_same and int(existing_same.get("position", 0) or 0) != position:
        await channels_collection.delete_one({"channel_id": channel_id})
    current = await channels_collection.find_one({"position": position}, {"_id": 0})
    created_at = (current or {}).get("created_at") or now
    await channels_collection.update_one(
        {"position": position},
        {
            "$set": {
                "channel_id": channel_id,
                "channel_title": str(title or ""),
                "channel_username": str(username or ""),
                "title": str(title or ""),
                "username": str(username or ""),
                "position": position,
                "active": True,
                "enabled": True,
                "updated_at": now,
                "created_at": created_at,
            },
        },
        upsert=True,
    )
    await remove_pending_requests_for_channel(channel_id)
    return _normalize_doc(await channels_collection.find_one({"position": position}, {"_id": 0}))


async def reindex_positions() -> None:
    docs = await get_all_channels()
    for pos, doc in enumerate(docs, start=1):
        if int(doc.get("position", 0) or 0) != pos:
            await channels_collection.update_one({"channel_id": int(doc["channel_id"])}, {"$set": {"position": pos, "updated_at": datetime.now(timezone.utc)}})


async def change_position(src_pos: int, dst_pos: int) -> None:
    docs = await get_all_channels()
    items = list(docs)
    if src_pos < 1 or dst_pos < 1 or src_pos > len(items) or dst_pos > len(items):
        return
    item = items.pop(src_pos - 1)
    items.insert(dst_pos - 1, item)
    for pos, doc in enumerate(items, start=1):
        await channels_collection.update_one({"channel_id": int(doc["channel_id"])}, {"$set": {"position": pos, "updated_at": datetime.now(timezone.utc)}})


async def get_channel_by_position(position: int) -> Optional[dict]:
    await ensure_indexes()
    return _normalize_doc(await channels_collection.find_one({"position": int(position)}, {"_id": 0}))


async def record_pending_request(user_id: int, channel_id: int) -> None:
    await ensure_indexes()
    now = datetime.now(timezone.utc)
    user_id = int(user_id)
    channel_id = int(channel_id)
    await pending_requests_collection.update_one(
        {"_id": f"{user_id}:{channel_id}"},
        {
            "$set": {
                "user_id": user_id,
                "channel_id": channel_id,
                "last_request_at": now,
            },
            "$setOnInsert": {
                "created_at": int(time.time()),
            },
        },
        upsert=True,
    )


async def has_pending_request(user_id: int, channel_id: int) -> bool:
    await ensure_indexes()
    doc = await pending_requests_collection.find_one(
        {"_id": f"{int(user_id)}:{int(channel_id)}"},
        {"_id": 1},
    )
    return bool(doc)


async def get_pending_request_channel_ids(user_id: int, channel_ids: List[int]) -> set[int]:
    await ensure_indexes()
    normalized_channel_ids = [int(channel_id) for channel_id in channel_ids]
    if not normalized_channel_ids:
        return set()

    cursor = pending_requests_collection.find(
        {
            "user_id": int(user_id),
            "channel_id": {"$in": normalized_channel_ids},
        },
        {"_id": 0, "channel_id": 1},
    )
    return {
        int(doc["channel_id"])
        async for doc in cursor
        if doc.get("channel_id") is not None
    }


async def remove_pending_request(user_id: int, channel_id: int) -> None:
    await ensure_indexes()
    await pending_requests_collection.delete_one({"_id": f"{int(user_id)}:{int(channel_id)}"})


async def remove_pending_requests(user_id: int, channel_ids: List[int]) -> None:
    await ensure_indexes()
    evidence_ids = [
        f"{int(user_id)}:{int(channel_id)}"
        for channel_id in channel_ids
    ]
    if evidence_ids:
        await pending_requests_collection.delete_many({"_id": {"$in": evidence_ids}})


invite_link_cache_collection = async_db["invite_link_cache"]


async def _ensure_invite_cache_index() -> None:
    global _INVITE_CACHE_INDEX_READY
    if _INVITE_CACHE_INDEX_READY:
        return
    await invite_link_cache_collection.create_index("channel_id", unique=True)
    _INVITE_CACHE_INDEX_READY = True


async def get_cached_invite_link(channel_id: int) -> Optional[str]:
    await _ensure_invite_cache_index()
    doc = await invite_link_cache_collection.find_one({"channel_id": int(channel_id)})
    if not doc:
        return None
    expires_at = doc.get("expires_at", 0)
    if time.time() > expires_at:
        return None
    return doc.get("invite_link")


async def set_cached_invite_link(channel_id: int, invite_link: str) -> None:
    await _ensure_invite_cache_index()
    expires_at = int(time.time()) + 24 * 3600
    await invite_link_cache_collection.update_one(
        {"channel_id": int(channel_id)},
        {
            "$set": {
                "channel_id": int(channel_id),
                "invite_link": str(invite_link),
                "expires_at": expires_at,
            }
        },
        upsert=True,
    )

