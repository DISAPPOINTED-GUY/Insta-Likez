from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Final, cast

from pymongo import ReturnDocument

from armada.__init__ import async_db

USERS_COLLECTION = async_db["users"]

BONUS_COOLDOWN_SECONDS: Final[int] = 86400
JACKPOT_ROLL: Final[int] = 6
BONUS_REWARD_TABLE: dict[int, tuple[int, int]] = {
	1: (1, 25),
	2: (2, 50),
	3: (3, 75),
	4: (4, 100),
	5: (10, 150),
	JACKPOT_ROLL: (15, 250),
}
_BONUS_LOCKS: dict[int, asyncio.Lock] = {}
_BONUS_LOCKS_GUARD = asyncio.Lock()

def get_bonus_reward(roll: int) -> tuple[int, int]:
	return BONUS_REWARD_TABLE.get(int(roll), (0, 0))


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
		"⌈ 🎲 ᴅᴀɪʟʏ ʙᴏɴᴜs ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		f"<b>You have already claimed your Daily Bonus❗\n\n Come Back In:</b> <code>{formatted_remaining}</code> <b> for another bonus🚩"
	)


def build_bonus_result_message(roll: int, hearts_reward: int, eyes_reward: int, new_hearts: int, new_eyes: int) -> str:
	roll = int(roll)
	if roll == JACKPOT_ROLL:
		return (
			"⌈ 🎲 ᴅᴀɪʟʏ ʙᴏɴᴜs ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"<b>🎁 Rewards</b>\n"
			f"❤️ Likes : <b>+{hearts_reward:,}</b>\n"
			f"👀 Views : <b>+{eyes_reward:,}</b>\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"<b>💰 Balance</b>\n"
			f"❤️ Likes : <b>{new_hearts:,}</b>\n"
			f"👀 Views : <b>{new_eyes:,}</b>"
		)

	return (
		"\u2308 \ud83c\udfb2 \u1d05\u1d00\u026a\u029f\u028f \u0299\u1d0f\u0274\u1d1as \u230b\n\n"
		f"<b>🎲 Roll: {roll}</b>\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>🎁 Rewards</b>\n"
		f"❤️ Likes : <b>+{hearts_reward:,}</b>\n"
		f"👀 Views : <b>+{eyes_reward:,}</b>\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>💰 Balance</b>\n"
		f"❤️ Likes : <b>{new_hearts:,}</b>\n"
		f"👀 Views : <b>{new_eyes:,}</b>"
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
	hearts, eyes = get_bonus_reward(roll)
	if hearts <= 0:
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
			"$inc": {
				"hearts": hearts,
				"eyes": eyes,
				"balance": hearts, # compatibility
				"likes": hearts, # compatibility
				"total_bonus_claims": 1,
			},
		},
		return_document=ReturnDocument.AFTER,
	)
	if claimed_user:
		from armada.database.system import increment_distributed_stats
		await increment_distributed_stats(hearts, eyes)
	return claimed_user or None


async def send_bonus_jackpot_reaction(client: Any, chat_id: int, message_id: int) -> None:
	try:
		if hasattr(client, "set_message_reaction"):
			try:
				await cast(Any, client.set_message_reaction(chat_id=chat_id, message_id=message_id, emoji="🎉", is_big=True))
				return
			except TypeError:
				pass

		await cast(Any, client.send_reaction(chat_id=chat_id, message_id=message_id, emoji="🎉", big=True))
	except Exception:
		return
