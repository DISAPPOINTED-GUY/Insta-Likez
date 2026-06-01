from datetime import datetime
from typing import List, Optional
from bson import ObjectId

from armada.__init__ import async_db

collection = async_db['prompt_rules']


async def ensure_indexes() -> None:
    await collection.create_index('threshold')


async def list_rules() -> List[dict]:
    # include _id so callers can edit/delete
    cursor = collection.find({}, {}).sort('threshold', 1)
    return [doc async for doc in cursor]


async def get_rules_count() -> int:
    return await collection.count_documents({})


async def add_rule(threshold: int, channel_positions: List[int]) -> dict:
    now = datetime.utcnow()
    doc = {'threshold': int(threshold), 'channel_positions': [int(p) for p in channel_positions], 'created_at': now, 'updated_at': now}
    await ensure_indexes()
    res = await collection.insert_one(doc)
    doc['_id'] = res.inserted_id
    return doc


def _coerce_id(rule_id):
    if isinstance(rule_id, ObjectId):
        return rule_id
    try:
        return ObjectId(str(rule_id))
    except Exception:
        return rule_id


async def update_rule(rule_id, threshold: int | None = None, channel_positions: List[int] | None = None) -> bool:
    rule_oid = _coerce_id(rule_id)
    update: dict = {'updated_at': datetime.utcnow()}
    if threshold is not None:
        update['threshold'] = int(threshold)
    if channel_positions is not None:
        update['channel_positions'] = [int(p) for p in channel_positions]
    res = await collection.update_one({'_id': rule_oid}, {'$set': update})
    return bool(res.modified_count)


async def delete_rule(rule_id) -> None:
    rule_oid = _coerce_id(rule_id)
    await collection.delete_one({'_id': rule_oid})


async def get_rule(rule_id) -> Optional[dict]:
    rule_oid = _coerce_id(rule_id)
    doc = await collection.find_one({'_id': rule_oid})
    return doc


async def match_rule(fetch_count: int) -> dict | None:
    # Find the rule with the highest threshold <= fetch_count
    cursor = collection.find({'threshold': {'$lte': int(fetch_count)}}).sort('threshold', -1).limit(1)
    docs = [doc async for doc in cursor]
    return docs[0] if docs else None
