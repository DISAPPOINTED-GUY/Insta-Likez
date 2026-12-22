from datetime import datetime, timezone
from armada.__init__ import system_collection

SYSTEM_DOC_ID = "global_system_stats"


async def _ensure_system_doc() -> dict:
	doc = await system_collection.find_one({"_id": SYSTEM_DOC_ID})
	if not doc:
		doc = {
			"_id": SYSTEM_DOC_ID,
			"uptime_start": datetime.now(timezone.utc),
			"historical_users": 0,
			"active_users": 0,
			"total_users": 0,
			"deleted_users": 0,
			"unreachable_users": 0,
			"successful_broadcasts": 0,
			"failed_broadcasts": 0,
			"attempted_broadcasts": 0,
			"total_fetched": 0,
			"last_cleanup_at": None,
			"last_broadcast_status": "unknown",
		}
		await system_collection.insert_one(doc)
	return doc


async def get_system_stats() -> dict:
	return await _ensure_system_doc()


async def increment_total_users() -> None:
	await system_collection.update_one(
		{"_id": SYSTEM_DOC_ID},
		{"$inc": {"total_users": 1}},
		upsert=True,
	)


async def increment_historical_users() -> None:
	await system_collection.update_one(
		{"_id": SYSTEM_DOC_ID},
		{"$inc": {"historical_users": 1}},
		upsert=True,
	)


async def record_broadcast_outcomes(successful: int = 0, failed: int = 0) -> None:
	successful = int(successful)
	failed = int(failed)
	attempted = successful + failed
	if attempted <= 0:
		return
	inc: dict[str, int] = {"attempted_broadcasts": attempted}
	if successful > 0:
		inc["successful_broadcasts"] = successful
	if failed > 0:
		inc["failed_broadcasts"] = failed
	await system_collection.update_one(
		{"_id": SYSTEM_DOC_ID},
		{"$inc": inc},
		upsert=True,
	)


async def record_broadcast_outcome(success: bool) -> None:
	await record_broadcast_outcomes(successful=1 if success else 0, failed=0 if success else 1)


async def set_last_broadcast_status(status: str) -> None:
	await system_collection.update_one(
		{"_id": SYSTEM_DOC_ID},
		{"$set": {"last_broadcast_status": status}},
		upsert=True,
	)


async def increment_distributed_stats(hearts: int, eyes: int) -> None:
	await system_collection.update_one(
		{"_id": SYSTEM_DOC_ID},
		{"$inc": {"hearts_distributed": int(hearts), "eyes_distributed": int(eyes)}},
		upsert=True,
	)

