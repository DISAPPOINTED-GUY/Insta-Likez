from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Final

from pymongo import ReturnDocument

from armada.__init__ import async_db

USERS_COLLECTION = async_db["users"]

BONUS_COOLDOWN_SECONDS: Final[int] = 86400
JACKPOT_ROLL: Final[int] = 6
BONUS_REWARD_TABLE: dict[int, int] = {
	1: 1,
	2: 2,
	3: 3,
	4: 4,
	5: 5,
	JACKPOT_ROLL: 10,
}

_BONUS_LOCKS: dict[int, asyncio.Lock] = {}
_BONUS_LOCKS_GUARD = asyncio.Lock()


def get_bonus_reward(roll: int) -> int:
	return int(BONUS_REWARD_TABLE.get(int(roll), 0))


def _coerce_timestamp(value) -> int | None:
	if value is None:
		return None
	if isinstance(value, datetime):
		if value.tzinfo is None:
			value = value.replace(tzinfo=timezone.utc)
		return int(value.timestamp())
	try:
		return int(value)
	except (TypeError, ValueError):
		return None


def get_daily_bonus_remaining_seconds(last_bonus_claim, *, now_ts: int | None = None) -> int:
	last_bonus_ts = _coerce_timestamp(last_bonus_claim)
	if last_bonus_ts is None:
		return 0

	now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
	remaining = BONUS_COOLDOWN_SECONDS - max(0, now_ts - last_bonus_ts)
	return max(0, int(remaining))


def format_bonus_cooldown(remaining_seconds: int) -> str:
	remaining_seconds = max(0, int(remaining_seconds))
	hours, remainder = divmod(remaining_seconds, 3600)
	minutes = remainder // 60
	return f"{hours}h {minutes}m"


def build_bonus_cooldown_message(remaining_seconds: int) -> str:
	formatted_remaining = format_bonus_cooldown(remaining_seconds)
	return (
		"⏳ Daily Bonus already claimed.\n\n"
		"Time Remaining:\n"
		f"{formatted_remaining}"
	)


def build_bonus_result_message(roll: int, reward: int, balance: int) -> str:
	roll = int(roll)
	reward = int(reward)
	balance = int(balance)
	if roll == JACKPOT_ROLL:
		return (
			"🎉 JACKPOT! 🎉\n\n"
			"🎲 You rolled a 6!\n\n"
			f"❤️ Reward: +{reward} Hearts\n\n"
			f"💰 Current Balance: {balance} Hearts\n\n"
			"⏰ Next Bonus:\n"
			"24 Hours"
		)

	return (
		f"🎲 Dice Result: {roll}\n\n"
		f"❤️ Reward: +{reward} Hearts\n\n"
		f"💰 Current Balance: {balance} Hearts\n\n"
		"⏰ Next Bonus:\n"
		"24 Hours"
	)


async def _get_bonus_lock(user_id: int) -> asyncio.Lock:
	user_id = int(user_id)
	async with _BONUS_LOCKS_GUARD:
		lock = _BONUS_LOCKS.get(user_id)
		if lock is None:
			lock = asyncio.Lock()
			_BONUS_LOCKS[user_id] = lock
		return lock


@asynccontextmanager
async def bonus_claim_guard(user_id: int):
	lock = await _get_bonus_lock(int(user_id))
	async with lock:
		yield


async def claim_daily_bonus(user_id: int, roll: int) -> dict | None:
	roll = int(roll)
	reward = get_bonus_reward(roll)
	if reward <= 0:
		return None

	now_ts = int(datetime.now(timezone.utc).timestamp())
	cutoff_ts = now_ts - BONUS_COOLDOWN_SECONDS
	claimed_user = await USERS_COLLECTION.find_one_and_update(
		{
			"$and": [
				{"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
				{
					"$or": [
						{"last_bonus_claim": None},
						{"last_bonus_claim": {"$exists": False}},
						{"last_bonus_claim": {"$lte": cutoff_ts}},
					],
				},
			],
		},
		{
			"$set": {"last_bonus_claim": now_ts},
			"$inc": {"balance": reward, "total_bonus_claims": 1},
		},
		return_document=ReturnDocument.AFTER,
	)
	return claimed_user or None


async def send_bonus_jackpot_reaction(client: object, chat_id: int, message_id: int) -> None:
	try:
		set_message_reaction = getattr(client, "set_message_reaction", None)
		if callable(set_message_reaction):
			try:
				await set_message_reaction(chat_id=chat_id, message_id=message_id, emoji="🎉", is_big=True)
				return
			except TypeError:
				pass

		await client.send_reaction(chat_id=chat_id, message_id=message_id, emoji="🎉", big=True)
	except Exception:
		return