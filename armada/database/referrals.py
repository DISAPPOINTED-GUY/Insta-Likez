from datetime import datetime, timezone

from armada.__init__ import async_db
from armada.database.users import increment_user_referrals, set_user_referrer
from pymongo.errors import DuplicateKeyError

_INDEX_READY = False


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

	await increment_user_referrals(referrer_id, 1)
	return True
