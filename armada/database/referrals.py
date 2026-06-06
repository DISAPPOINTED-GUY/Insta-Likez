from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Final

from armada.__init__ import async_db
from armada.database.users import (
	add_user,
	get_user,
	mark_referral_rewarded,
	reward_user_referral,
	set_pending_referrer,
	set_user_referrer,
	claim_user_welcome_bonus,
)
from pyrogram.enums import ParseMode
from armada.utils.message_safe import safe_send_photo
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

_INDEX_READY = False

REFERRAL_RECORDS_COLLECTION = async_db["referrals"]
PENDING_REFERRALS_COLLECTION = async_db["pending_referrals"]

REFERRAL_REWARD_TIERS: dict[str, int] = {
	"tier_1": 10,
	"after_first_withdrawal": 15,
}

DEFAULT_REFERRAL_TIER: Final[str] = "tier_1"


async def ensure_indexes() -> None:
	global _INDEX_READY
	if _INDEX_READY:
		return

	await REFERRAL_RECORDS_COLLECTION.create_index("referrer_id")
	await REFERRAL_RECORDS_COLLECTION.create_index("referred_user_id", unique=True)
	await PENDING_REFERRALS_COLLECTION.create_index("user_id", unique=True)
	await PENDING_REFERRALS_COLLECTION.create_index("pending_referrer")
	_INDEX_READY = True


def get_referral_reward(user_doc: dict | None = None) -> tuple[int, int]:
	user_doc = user_doc or {}
	has_withdrawn = bool(user_doc.get("has_withdrawn", False) or user_doc.get("first_withdrawal_done", False))
	if has_withdrawn:
		return 15, 150
	return 10, 100


async def get_reward_for_user(user_id: int) -> tuple[int, int]:
	user_doc = await get_user(int(user_id))
	return get_referral_reward(user_doc)


async def ensure_pending_referral(user_id: int, referrer_id: int) -> bool:
	await ensure_indexes()
	user_id = int(user_id)
	referrer_id = int(referrer_id)
	if user_id == referrer_id:
		return False

	pending = await PENDING_REFERRALS_COLLECTION.find_one_and_update(
		{"user_id": user_id},
		{
			"$set": {
				"user_id": user_id,
				"pending_referrer": referrer_id,
				"referral_rewarded": False,
				"updated_at": datetime.now(timezone.utc),
			},
			"$setOnInsert": {
				"created_at": datetime.now(timezone.utc),
			},
		},
		upsert=True,
		return_document=ReturnDocument.AFTER,
	)
	if pending is None:
		return False

	await set_pending_referrer(user_id, referrer_id)
	return True


async def get_pending_referral(user_id: int) -> dict | None:
	await ensure_indexes()
	return await PENDING_REFERRALS_COLLECTION.find_one({"user_id": int(user_id)}, {"_id": 0})


async def clear_pending_referral(user_id: int) -> None:
	await ensure_indexes()
	await PENDING_REFERRALS_COLLECTION.delete_one({"user_id": int(user_id)})


async def release_pending_referral(user_id: int) -> None:
	await ensure_indexes()
	await PENDING_REFERRALS_COLLECTION.update_one(
		{"user_id": int(user_id)},
		{
			"$set": {
				"referral_rewarded": False,
				"rewarded_at": None,
			}
		},
		upsert=False,
	)


async def create_referral_record(referrer_id: int, referred_user_id: int, reward: int) -> bool:
	await ensure_indexes()
	try:
		await REFERRAL_RECORDS_COLLECTION.insert_one(
			{
				"referrer_id": int(referrer_id),
				"referred_user_id": int(referred_user_id),
				"reward": int(reward),
				"created_at": datetime.now(timezone.utc),
			}
		)
		return True
	except DuplicateKeyError:
		return False


async def build_referral_message(
	referred_user_id: int,
	hearts_reward: int,
	eyes_reward: int,
	referrer_hearts: int,
	referrer_eyes: int,
) -> str:
	user_doc = await get_user(int(referred_user_id))
	display_name = ""
	if user_doc:
		first_name = str(user_doc.get("first_name") or "").strip()
		last_name = str(user_doc.get("last_name") or "").strip()
		full_name = " ".join(part for part in [first_name, last_name] if part).strip()
		if full_name:
			display_name = full_name
		else:
			username = str(user_doc.get("username") or "").strip().lstrip("@")
			if username:
				display_name = f"@{username}"
	if not display_name:
		display_name = f"User {referred_user_id}"

	if referred_user_id and int(referred_user_id) > 0:
		identity_block = f'👤 New Referral\n\n<a href="tg://user?id={int(referred_user_id)}">{escape(display_name)}</a>'
	else:
		identity_block = f'👤 New Referral\n\n{escape(display_name)}'

	return (
		"⌈ 👥 ʀᴇғᴇʀʀᴀʟs ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>🎉 Referral Successful</b>\n\n"
		f"{identity_block}\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>🎁 Rewards Added</b>\n\n"
		f"❤️ Likes : <b>+{hearts_reward:,}</b>\n"
		f"👀 Views : <b>+{eyes_reward:,}</b>"
	)


async def notify_referrer(
	client,
	referrer_id: int,
	referred_user_id: int,
	hearts_reward: int,
	eyes_reward: int,
) -> None:
	referrer_doc = await get_user(int(referrer_id))
	if not referrer_doc:
		return

	referrer_hearts = int(referrer_doc.get("hearts", 0) or 0)
	referrer_eyes = int(referrer_doc.get("eyes", 0) or 0)
	text = await build_referral_message(
		referred_user_id,
		hearts_reward,
		eyes_reward,
		referrer_hearts,
		referrer_eyes,
	)
	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "succesfull_referral.png")

	await safe_send_photo(
		client,
		int(referrer_id),
		photo_path,
		caption=text,
		parse_mode=ParseMode.HTML,
	)


async def save_referral_intent(referrer_id: int, referred_user_id: int) -> bool:
	await ensure_indexes()
	referrer_id = int(referrer_id)
	referred_user_id = int(referred_user_id)
	if referrer_id == referred_user_id:
		return False
	if not await get_user(referrer_id):
		return False
	return await ensure_pending_referral(referred_user_id, referrer_id)


async def claim_pending_referral(referred_user_id: int) -> dict | None:
	"""Atomically claim a pending referral for reward processing."""
	await ensure_indexes()
	claimed = await PENDING_REFERRALS_COLLECTION.find_one_and_update(
		{
			"user_id": int(referred_user_id),
			"referral_rewarded": {"$ne": True},
		},
		{
			"$set": {
				"referral_rewarded": True,
				"rewarded_at": datetime.now(timezone.utc),
			}
		},
		return_document=ReturnDocument.AFTER,
	)
	return claimed or None


async def finalize_pending_referral(referred_user_id: int, client=None) -> dict | None:
	await ensure_indexes()
	referred_user_id = int(referred_user_id)
	claimed = await claim_pending_referral(referred_user_id)
	if not claimed:
		return None

	referrer_id = int(claimed.get("pending_referrer") or 0)
	if referrer_id <= 0:
		await clear_pending_referral(referred_user_id)
		return None

	referred_user_doc = await get_user(referred_user_id)
	if not referred_user_doc:
		await clear_pending_referral(referred_user_id)
		return None

	referrer_doc = await get_user(referrer_id)
	if not referrer_doc:
		await clear_pending_referral(referred_user_id)
		return None

	# 1. Get referral reward (based on referrer's tier)
	hearts_reward, eyes_reward = get_referral_reward(referrer_doc)

	# 2. Record referral record
	if not await create_referral_record(referrer_id, referred_user_id, hearts_reward):
		await release_pending_referral(referred_user_id)
		return None

	# 3. Set referred user's referrer and reward referrer
	await set_user_referrer(referred_user_id, referrer_id)
	await reward_user_referral(referrer_id, hearts_reward, eyes_reward)
	await mark_referral_rewarded(referred_user_id, True)

	# 4. Increment system stats for referrer's reward
	from armada.database.system import increment_distributed_stats
	await increment_distributed_stats(hearts_reward, eyes_reward)

	# 5. Notify referrer
	if client is not None:
		try:
			await notify_referrer(client, referrer_id, referred_user_id, hearts_reward, eyes_reward)
		except Exception:
			pass

	# 6. Welcome bonus for referred user (if not already claimed)
	welcome_bonus_claimed = False
	welcome_claimed_db = bool(referred_user_doc.get("welcome_bonus_claimed", False))
	if not welcome_claimed_db:
		if await claim_user_welcome_bonus(referred_user_id, 20, 200):
			await increment_distributed_stats(20, 200)
			welcome_bonus_claimed = True

	await clear_pending_referral(referred_user_id)

	return {
		"referrer_id": referrer_id,
		"referred_user_id": referred_user_id,
		"reward": hearts_reward,
		"welcome_claimed": welcome_bonus_claimed,
	}


async def send_welcome_bonus_screen(client, user_id: int):
	text = (
		"⌈ 🎁 ᴡᴇʟᴄᴏᴍᴇ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"🎊 <b>Welcome to our bot</b>\n\n"
		"<b>As a thank-you for joining, we've added a free starter reward to your balance.</b>\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"❤️ Likes : <b>+20</b>\n"
		"👀 Views : <b>+200</b>\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"🎯 Complete daily rewards and referrals to earn more."
	)
	try:
		welcome_msg = await client.send_message(user_id, text, parse_mode=ParseMode.HTML)
		if welcome_msg:
			from armada.database.daily_bonus import send_bonus_jackpot_reaction
			await send_bonus_jackpot_reaction(client, user_id, welcome_msg.id)
	except Exception:
		pass
