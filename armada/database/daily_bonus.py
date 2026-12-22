from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Final, cast

from pymongo import ReturnDocument

from pyrogram.enums import ParseMode
from armada.__init__ import async_db, logger
from armada.utils.message_safe import safe_send_photo
from armada.database.users import get_user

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
_BONUS_LOCKS: dict[int, tuple[asyncio.Lock, int]] = {}
_BONUS_LOCKS_GUARD = asyncio.Lock()

STREAK_REWARDS = {
	3: {"hearts": 5, "eyes": 200},
	7: {"hearts": 10, "eyes": 500},
	14: {"hearts": 20, "eyes": 1000},
	30: {"hearts": 50, "eyes": 5000}
}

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


def build_bonus_cooldown_message(remaining_seconds: int, streak: int) -> str:
	formatted_remaining = format_bonus_cooldown(remaining_seconds)
	return (
		"<b>⌈ 🎲 ᴅᴀɪʟʏ ʙᴏɴᴜs ⌋</b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		f"<b>You have already claimed your Daily Bonus❗\n\nCome Back In:</b> <code>{formatted_remaining}</code> <b> for another Bonus 🎁 </b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		f"🔥 Current Streak : <b>{streak} Days</b>"
	)


def build_bonus_result_message(roll: int, hearts_reward: int, eyes_reward: int, new_hearts: int, new_eyes: int, streak: int) -> str:
	roll = int(roll)
	if roll == JACKPOT_ROLL:
		return (
			"<b>⌈ 🎲 ᴅᴀɪʟʏ ʙᴏɴᴜs ⌋</b>\n\n"
			"<b>━━━━━━━━━━━━━━</b>\n\n"
			"<b>🎁 Rewards</b>\n"
			f"❤️ Likes : <b>+{hearts_reward:,}</b>\n"
			f"👀 Views : <b>+{eyes_reward:,}</b>\n\n"
			"<b>━━━━━━━━━━━━━━</b>\n\n"
			"<b>💰 Balance</b>\n"
			f"❤️ Likes : <b>{new_hearts:,}</b>\n"
			f"👀 Views : <b>{new_eyes:,}</b>\n\n"
			"<b>━━━━━━━━━━━━━━</b>\n\n"
			f"🔥 Current Streak : <b>{streak} Days</b>"
		)

	return (
		"<b>\u2308 \ud83c\udfb2 \u1d05\u1d00\u026a\u029f\u028f \u0299\u1d0f\u0274\u1d1as \u230b</b>\n\n"
		f"<b>🎲 Roll: {roll}</b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		"<b>🎁 Rewards</b>\n"
		f"❤️ Likes : <b>+{hearts_reward:,}</b>\n"
		f"👀 Views : <b>+{eyes_reward:,}</b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		"<b>💰 Balance</b>\n"
		f"❤️ Likes : <b>{new_hearts:,}</b>\n"
		f"👀 Views : <b>{new_eyes:,}</b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		f"🔥 Current Streak : <b>{streak} Days</b>"
	)


@asynccontextmanager
async def bonus_claim_guard(user_id: int):
	uid = int(user_id)
	async with _BONUS_LOCKS_GUARD:
		lock, count = _BONUS_LOCKS.get(uid, (asyncio.Lock(), 0))
		_BONUS_LOCKS[uid] = (lock, count + 1)
	try:
		async with lock:
			yield
	finally:
		async with _BONUS_LOCKS_GUARD:
			cur_lock, cur_count = _BONUS_LOCKS.get(uid, (lock, 1))
			if cur_count <= 1:
				_BONUS_LOCKS.pop(uid, None)
			else:
				_BONUS_LOCKS[uid] = (cur_lock, cur_count - 1)


async def claim_daily_bonus(user_id: int, roll: int, client=None) -> dict | None:
	roll = int(roll)
	hearts, eyes = get_bonus_reward(roll)
	if hearts <= 0:
		return None

	user_doc = await get_user(user_id)
	if not user_doc:
		return None

	now_ts = int(datetime.now(timezone.utc).timestamp())
	cutoff_ts = now_ts - BONUS_COOLDOWN_SECONDS
	cutoff_dt = datetime.fromtimestamp(cutoff_ts, tz=timezone.utc)
	last_bonus_claim = user_doc.get("last_bonus_claim")

	# 1. Calculate streak
	current_streak = int(user_doc.get("daily_streak", 0) or 0)
	highest_streak = int(user_doc.get("highest_streak", 0) or 0)

	if last_bonus_claim is None:
		new_streak = 1
	else:
		last_bonus_ts = _coerce_timestamp(last_bonus_claim)
		if last_bonus_ts is None:
			new_streak = 1
		else:
			time_diff = now_ts - last_bonus_ts
			# If claim is within 48 hours (cooldown + 24 hours grace), it is consecutive
			if time_diff <= 172800:
				new_streak = current_streak + 1
			else:
				new_streak = 1

	new_highest = max(highest_streak, new_streak)

	# 2. Check for streak rewards
	streak_hearts = 0
	streak_eyes = 0
	if new_streak in STREAK_REWARDS:
		streak_hearts = STREAK_REWARDS[new_streak]["hearts"]
		streak_eyes = STREAK_REWARDS[new_streak]["eyes"]

	# 3. Atomically enforce cooldown and update database
	inc_query = {
		"hearts": hearts + streak_hearts,
		"eyes": eyes + streak_eyes,
		"balance": hearts + streak_hearts,
		"likes": hearts + streak_hearts,
		"total_bonus_claims": 1,
	}

	set_query = {
		"last_bonus_claim": now_ts,
		"daily_streak": new_streak,
		"highest_streak": new_highest,
	}

	cooldown_filter = {
		"$or": [
			{"last_bonus_claim": None},
			{"last_bonus_claim": {"$exists": False}},
			{"last_bonus_claim": {"$lte": cutoff_ts}},
			{"last_bonus_claim": {"$lte": cutoff_dt}},
		]
	}

	claimed_user = await USERS_COLLECTION.find_one_and_update(
		{
			"$and": [
				{"$or": [{"user_id": int(user_id)}, {"_id": int(user_id)}]},
				cooldown_filter,
			]
		},
		{
			"$inc": inc_query,
			"$set": set_query
		},
		return_document=ReturnDocument.AFTER
	)

	if claimed_user:
		from armada.database.system import increment_distributed_stats
		await increment_distributed_stats(hearts + streak_hearts, eyes + streak_eyes)

		# Check and trigger tier upgrade on reaching withdrawal milestone
		from armada.database.referrals import check_and_trigger_tier_upgrade
		await check_and_trigger_tier_upgrade(client, user_id, claimed_user)

		# 4. Trigger streak milestone notification if achieved
		if streak_hearts > 0 and client is not None:
			try:
				text = (
					"<b>⌈ 🔥 sᴛʀᴇᴀᴋ ʀᴇᴡᴀʀᴅ ⌋</b>\n\n"
					"<b>━━━━━━━━━━━━━━</b>\n\n"
					f"🔥 <b>{new_streak} Day Streak Reached</b>\n\n"
					f"You've claimed your Daily Bonus for {new_streak} days in a row.\n\n"
					"<b>━━━━━━━━━━━━━━</b>\n\n"
					"🎁 <b>Bonus Rewards Added</b>\n\n"
					f"❤️ Likes : <b>+{streak_hearts:,}</b>\n"
					f"👀 Views : <b>+{streak_eyes:,}</b>\n\n"
					"<b>━━━━━━━━━━━━━━</b>\n\n"
					"🚀 Don't break your streak."
				)
				import os
				photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "daily_bonus.png")
				await safe_send_photo(
					client,
					user_id,
					photo_path,
					caption=text,
					parse_mode=ParseMode.HTML
				)
			except Exception:
				logger.exception("Failed to send streak notification to user %s", user_id)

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
