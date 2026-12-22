from datetime import datetime, timezone

from armada.__init__ import EMPERORS, users_collection, active_users_collection, async_db
from armada.database.forcesub_channels import get_channels_count
from armada.database.prompt_rules import get_rules_count
from armada.database.system import get_system_stats



def _as_int(value, default: int = 0) -> int:
	try:
		return int(value)
	except (TypeError, ValueError):
		return int(default)


async def _get_uptime_seconds(system_stats: dict) -> int:
	uptime_start = system_stats.get("uptime_start")
	if not uptime_start:
		return 0
	if getattr(uptime_start, "tzinfo", None) is None:
		uptime_start = uptime_start.replace(tzinfo=timezone.utc)
	return max(0, int((datetime.now(timezone.utc) - uptime_start).total_seconds()))


async def _get_active_users_count(system_stats: dict) -> int:
	active_users = _as_int(system_stats.get("active_users", 0))
	if active_users > 0:
		return active_users
	return await active_users_collection.count_documents({})


async def get_global_stats() -> dict:
	system_stats = await get_system_stats()
	uptime_seconds = await _get_uptime_seconds(system_stats)
	historical_users = _as_int(system_stats.get("historical_users", 0))

	# Dynamic counts:
	total_users_count = await users_collection.count_documents({})
	active_users = await active_users_collection.count_documents({})
	normal_users = max(0, total_users_count - active_users)
	deleted_users = _as_int(system_stats.get("deleted_users", 0))
	unreachable_users = _as_int(system_stats.get("unreachable_users", 0))
	successful_broadcasts = _as_int(system_stats.get("successful_broadcasts", 0))
	failed_broadcasts = _as_int(system_stats.get("failed_broadcasts", 0))
	attempted_broadcasts = _as_int(system_stats.get("attempted_broadcasts", successful_broadcasts + failed_broadcasts))
	broadcast_health = (successful_broadcasts / attempted_broadcasts * 100.0) if attempted_broadcasts > 0 else 0.0
	last_cleanup_at = system_stats.get("last_cleanup_at")
	if last_cleanup_at is not None and getattr(last_cleanup_at, "tzinfo", None) is None:
		last_cleanup_at = last_cleanup_at.replace(tzinfo=timezone.utc)
	hearts_distributed = _as_int(system_stats.get("hearts_distributed", 0))
	eyes_distributed = _as_int(system_stats.get("eyes_distributed", 0))

	referrals_collection = async_db["referrals"]
	total_referrals = await referrals_collection.count_documents({})

	cursor_bonus = users_collection.aggregate([{"$group": {"_id": None, "total": {"$sum": "$total_bonus_claims"}}}])
	list_bonus = await cursor_bonus.to_list(1)
	bonus_claims = list_bonus[0]["total"] if list_bonus else 0

	cursor_withdraw = users_collection.aggregate([{"$group": {"_id": None, "total": {"$sum": "$withdrawals"}}}])
	list_withdraw = await cursor_withdraw.to_list(1)
	total_withdrawals = list_withdraw[0]["total"] if list_withdraw else 0

	conversion_rate = round((active_users / total_users_count * 100.0), 2) if total_users_count > 0 else 0.0

	return {
		"total_users_count": int(total_users_count),
		"total_users": int(total_users_count),
		"historical_users": int(historical_users),
		"normal_users": int(normal_users),
		"active_users": int(active_users),
		"deleted_users": int(deleted_users),
		"unreachable_users": int(unreachable_users),
		"successful_lookups": _as_int(system_stats.get("total_fetched", 0)),
		"successful_broadcasts": int(successful_broadcasts),
		"failed_broadcasts": int(failed_broadcasts),
		"attempted_broadcasts": int(attempted_broadcasts),
		"broadcast_health": float(broadcast_health),
		"force_sub_channels": int(await get_channels_count()),
		"prompt_rules": int(await get_rules_count()),
		"last_cleanup_at": last_cleanup_at,
		"last_broadcast_status": str(system_stats.get("last_broadcast_status", "unknown") or "unknown"),
		"total_emperors": len({int(user_id) for user_id in EMPERORS}),
		"uptime": int(uptime_seconds),
		"total_referrals": int(total_referrals),
		"hearts_distributed": int(hearts_distributed),
		"eyes_distributed": int(eyes_distributed),
		"bonus_claims": int(bonus_claims),
		"total_orders": 0,
		"likes_ordered": 0,
		"total_withdrawals": int(total_withdrawals),
		"total_withdrawal_value": 0,
		"conversion_rate": float(conversion_rate),
	}


async def get_total_bot_stats() -> dict:
	"""Public user stats payload."""
	data = await get_global_stats()
	return {
		"total_users": data["total_users_count"],
		"total_referrals": data["total_referrals"],
		"hearts_distributed": data["hearts_distributed"],
		"eyes_distributed": data["eyes_distributed"],
		"bonus_claims": data["bonus_claims"],
		"total_withdrawals": data["total_withdrawals"],
		"uptime": data["uptime"],
	}


async def get_emperor_stats() -> dict:
	return await get_global_stats()