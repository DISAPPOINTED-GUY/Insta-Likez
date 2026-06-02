from datetime import datetime, timezone

from armada.__init__ import async_db
from armada.database.users import (
	clear_pending_referrer,
	get_pending_referrer,
	get_user,
	reward_user_referral,
	set_pending_referrer,
	set_user_referrer,
)
from pymongo.errors import DuplicateKeyError

_INDEX_READY = False
REFERRAL_REWARD_LIKES = 10


def _get_collection():
	return async_db["referrals"]


async def _ensure_index() -> None:
	global _INDEX_READY
	if _INDEX_READY:
		return

	collection = _get_collection()
	await collection.create_index("referred_id", unique=True)
	await collection.create_index("referrer_id")
	_INDEX_READY = True


async def register_referral(referrer_id: int, referred_id: int) -> bool:
	await _ensure_index()
	referrer_id = int(referrer_id)
	referred_id = int(referred_id)
	if referrer_id == referred_id:
		return False

	stored = await set_user_referrer(referred_id, referrer_id)
	if not stored:
		return False

	collection = _get_collection()
	try:
		await collection.insert_one(
			{
				"referrer_id": referrer_id,
				"referred_id": referred_id,
				"created_at": datetime.now(timezone.utc),
			}
		)
	except DuplicateKeyError:
		return False

	await reward_user_referral(referrer_id, REFERRAL_REWARD_LIKES)
	return True


async def save_referral_intent(referrer_id: int, referred_id: int) -> bool:
	referrer_id = int(referrer_id)
	referred_id = int(referred_id)
	if referrer_id == referred_id:
		return False
	if not await get_user(referrer_id):
		return False
	return await set_pending_referrer(referred_id, referrer_id)


async def finalize_pending_referral(referred_id: int) -> bool:
	referred_id = int(referred_id)
	referrer_id = await get_pending_referrer(referred_id)
	if referrer_id is None:
		return False

	try:
		return await register_referral(referrer_id, referred_id)
	finally:
		await clear_pending_referrer(referred_id)
