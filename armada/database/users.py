from armada.__init__ import active_users_collection
from armada.__init__ import users_collection
from armada.database.system import increment_total_users, increment_historical_users
from datetime import datetime, timezone

_index_ready = False


def _normalize_user_document(document: dict | None) -> dict | None:
  if not document:
    return None

  user_id = document.get("user_id")
  if user_id is None:
    user_id = document.get("_id")
    if user_id is not None:
      document["user_id"] = user_id

  if document.get("_id") is None and user_id is not None:
    document["_id"] = user_id

  return document


async def _ensure_users_index() -> None:
  global _index_ready
  if _index_ready:
    return

  await users_collection.create_index("user_id", unique=True)
  _index_ready = True


async def add_user(user_id: int, first_name: str | None = None, last_name: str | None = None, username: str | None = None) -> None:
  await _ensure_users_index()
  now = datetime.now(timezone.utc)
  user_id = int(user_id)
  existed_in_users = await users_collection.find_one({"$or": [{"user_id": user_id}, {"_id": user_id}]}, {"_id": 1})
  existed_in_active = await active_users_collection.find_one({"user_id": user_id}, {"_id": 1})
  
  set_fields = {
    "last_active": now,
    "account_status": "normal",
    "blocked_at": None,
    "blocked_reason": None,
    "deleted_at": None,
    "invalid_at": None,
  }
  if first_name is not None:
    set_fields["first_name"] = first_name
  if last_name is not None:
    set_fields["last_name"] = last_name
  if username is not None:
    set_fields["username"] = username

  result = await users_collection.update_one(
    {"$or": [{"user_id": user_id}, {"_id": user_id}]},
    {
      "$setOnInsert": {
        "_id": user_id,
        "user_id": user_id,
        "first_seen": now,
        "joined_at": now,
        "likes": 0,
        "balance": 0,
        "referrals": 0,
        "total_referrals": 0,
        "withdrawals": 0,
        "referred_by": None,
        "pending_referrer": None,
        "referral_rewarded": False,
        "referral_rewarded_at": None,
        "force_sub_verified": False,
        "force_sub_verified_at": None,
        "first_withdrawal_done": False,
        "last_bonus": None,
        "last_bonus_claim": None,
        "total_bonus_claims": 0,
        "hearts": 0,
        "eyes": 0,
        "welcome_bonus_claimed": False,
        "has_withdrawn": False,
        "first_name": first_name,
        "last_name": last_name,
        "username": username,
      },
      "$set": set_fields,
    },
    upsert=True,
  )
  if getattr(result, "upserted_id", None) is not None:
    await increment_total_users()
    if not existed_in_active:
      await increment_historical_users()
  elif not existed_in_users and not existed_in_active:
    await increment_historical_users()


async def get_user(user_id: int) -> dict | None:
  await _ensure_users_index()
  document = await users_collection.find_one({"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]})
  return _normalize_user_document(document)


async def set_user_referrer(user_id: int, referrer_id: int) -> bool:
  await _ensure_users_index()
  user_id = int(user_id)
  referrer_id = int(referrer_id)
  if user_id == referrer_id:
    return False

  result = await users_collection.update_one(
    {
      "$and": [
        {"$or": [{"user_id": user_id}, {"_id": user_id}]},
        {"$or": [{"referred_by": None}, {"referred_by": {"$exists": False}}]},
      ]
    },
    {"$set": {"referred_by": referrer_id, "pending_referrer": None}},
    upsert=False,
  )
  return bool(getattr(result, "modified_count", 0) or getattr(result, "matched_count", 0))


async def set_pending_referrer(user_id: int, referrer_id: int) -> bool:
  await _ensure_users_index()
  user_id = int(user_id)
  referrer_id = int(referrer_id)
  if user_id == referrer_id:
    return False

  result = await users_collection.update_one(
    {
      "$and": [
        {"$or": [{"user_id": user_id}, {"_id": user_id}]},
        {"$or": [{"referred_by": None}, {"referred_by": {"$exists": False}}]},
        {"$or": [{"pending_referrer": None}, {"pending_referrer": {"$exists": False}}]},
      ]
    },
    {"$set": {"pending_referrer": referrer_id}},
    upsert=False,
  )
  return bool(getattr(result, "modified_count", 0) or getattr(result, "matched_count", 0))


async def get_pending_referrer(user_id: int) -> int | None:
  user = await get_user(int(user_id))
  value = (user or {}).get("pending_referrer")
  if value is None:
    return None
  try:
    return int(value)
  except (TypeError, ValueError):
    return None


async def clear_pending_referrer(user_id: int) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
    {"$set": {"pending_referrer": None}},
    upsert=False,
  )


async def is_force_sub_verified(user_id: int) -> bool:
  user = await get_user(int(user_id))
  return bool((user or {}).get("force_sub_verified", False))


async def mark_force_sub_verified(user_id: int) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
    {
      "$set": {
        "force_sub_verified": True,
        "force_sub_verified_at": datetime.now(timezone.utc),
      },
    },
    upsert=False,
  )


async def increment_user_referrals(user_id: int, amount: int = 1) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
    {"$inc": {"referrals": int(amount), "total_referrals": int(amount)}},
    upsert=False,
  )


async def increment_user_likes(user_id: int, amount: int) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
    {"$inc": {"likes": int(amount), "balance": int(amount)}},
    upsert=False,
  )


async def reward_user_referral(user_id: int, hearts: int, eyes: int) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
    {
      "$inc": {
        "referrals": 1,
        "total_referrals": 1,
        "hearts": int(hearts),
        "eyes": int(eyes),
        # compatibility:
        "likes": int(hearts),
        "balance": int(hearts),
      }
    },
    upsert=False,
  )
  await active_users_collection.update_one(
    {"user_id": int(user_id)},
    {"$setOnInsert": {"user_id": int(user_id), "promoted_at": datetime.now(timezone.utc)}},
    upsert=True,
  )


async def claim_user_welcome_bonus(user_id: int, hearts: int, eyes: int) -> bool:
  await _ensure_users_index()
  result = await users_collection.update_one(
    {
      "$and": [
        {"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
        {"$or": [{"welcome_bonus_claimed": False}, {"welcome_bonus_claimed": {"$exists": False}}]},
      ]
    },
    {
      "$set": {
        "welcome_bonus_claimed": True,
      },
      "$inc": {
        "hearts": int(hearts),
        "eyes": int(eyes),
        # compatibility:
        "balance": int(hearts),
        "likes": int(hearts),
      }
    },
    upsert=False,
  )
  return bool(getattr(result, "modified_count", 0))


async def mark_referral_rewarded(user_id: int, rewarded: bool = True) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
    {
      "$set": {
        "referral_rewarded": bool(rewarded),
        "referral_rewarded_at": datetime.now(timezone.utc) if rewarded else None,
      }
    },
    upsert=False,
  )


async def mark_user_blocked(user_id: int, reason: str | None = None) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"user_id": int(user_id)},
    {
      "$set": {
        "account_status": "blocked",
        "blocked_at": datetime.now(timezone.utc),
        "blocked_reason": str(reason or "blocked by telegram"),
      },
    },
    upsert=True,
  )


async def mark_user_deleted(user_id: int) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"user_id": int(user_id)},
    {
      "$set": {
        "account_status": "deleted",
        "deleted_at": datetime.now(timezone.utc),
      },
    },
    upsert=True,
  )


async def mark_user_invalid(user_id: int) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"user_id": int(user_id)},
    {
      "$set": {
        "account_status": "invalid",
        "invalid_at": datetime.now(timezone.utc),
      },
    },
    upsert=True,
  )


async def update_last_active(user_id: int) -> None:
  await _ensure_users_index()
  await users_collection.update_one(
    {"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
    {"$set": {"last_active": datetime.now(timezone.utc)}},
    upsert=False,
  )
