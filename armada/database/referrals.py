from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Final

from armada.__init__ import async_db, logger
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
	withdrawal_milestone_hit = bool(user_doc.get("withdrawal_milestone_hit", False))
	if has_withdrawn or withdrawal_milestone_hit:
		return 15, 150
	return 10, 100


async def check_and_trigger_tier_upgrade(client, user_id: int, user_doc: dict | None = None) -> bool:
	if not user_doc:
		user_doc = await get_user(user_id)
	if not user_doc:
		return False

	# If already hit or withdrawn, skip
	if bool(user_doc.get("withdrawal_milestone_hit", False)) or bool(user_doc.get("has_withdrawn", False)) or bool(user_doc.get("first_withdrawal_done", False)):
		return False

	hearts = int(user_doc.get("hearts", 0) or 0)
	eyes = int(user_doc.get("eyes", 0) or 0)

	# Milestone requirements: 50 hearts or 500 eyes
	if hearts >= 50 or eyes >= 500:
		from armada.database.users import users_collection
		await users_collection.update_one(
			{"$or": [{"user_id": user_id}, {"_id": user_id}]},
			{"$set": {"withdrawal_milestone_hit": True}}
		)

		# Promote normal to active user if they reach this milestone without referrals
		total_referrals = int(user_doc.get("total_referrals", user_doc.get("referrals", 0)) or 0)
		if total_referrals == 0:
			from armada.database.users import active_users_collection
			await active_users_collection.update_one(
				{"user_id": int(user_id)},
				{"$setOnInsert": {"user_id": int(user_id), "promoted_at": datetime.now(timezone.utc)}},
				upsert=True,
			)

		# Notify the user
		if client is not None:
			try:
				text = (
					"<b>⌈ 🏅 ᴛɪᴇʀ ᴜᴘɢʀᴀᴅᴇ ⌋</b>\n\n"
					"<b>━━━━━━━━━━━━━━</b>\n\n"
					"🎉 <b>Congratulations!</b>\n\n"
					"You have successfully reached the <b>Withdrawal Milestone</b>.\n\n"
					"<b>━━━━━━━━━━━━━━</b>\n\n"
					"🎁 <b>Tier 2 Referral Bonus Unlocked</b>\n\n"
					"Your reward per successful referral has been upgraded:\n\n"
					"❤️ Likes : <b>+15</b> (was +10)\n"
					"👀 Views : <b>+150</b> (was +100)\n\n"
					"<b>━━━━━━━━━━━━━━</b>\n\n"
					"🚀 Keep sharing your link to earn even more!"
				)
				import os
				photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "choose_order.png")
				await safe_send_photo(
					client,
					user_id,
					photo_path,
					caption=text,
					parse_mode=ParseMode.HTML
				)
			except Exception:
				pass
		return True
	return False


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


REFERRAL_MILESTONES = {
	5: {"hearts": 25, "eyes": 500},
	10: {"hearts": 75, "eyes": 1500},
	25: {"hearts": 250, "eyes": 5000},
	50: {"hearts": 750, "eyes": 15000}
}

def get_milestone_hook(total_referrals: int) -> str:
	if total_referrals < 5:
		remaining = 5 - total_referrals
	elif total_referrals < 10:
		remaining = 10 - total_referrals
	elif total_referrals < 25:
		remaining = 25 - total_referrals
	elif total_referrals < 50:
		remaining = 50 - total_referrals
	else:
		return "🚀 You have unlocked all milestone rewards! Keep sharing to earn more."
		
	if remaining == 1:
		return "🚀 Only 1 more referral until your next milestone reward."
	elif remaining == 2:
		return "🚀 Only 2 more referrals until your next milestone reward."
	else:
		return "🚀 Keep inviting friends to unlock milestone rewards."

def get_next_milestone_details(total_referrals: int) -> tuple[int, int, int]:
	if total_referrals < 5:
		return 5, 25, 500
	elif total_referrals < 10:
		return 10, 75, 1500
	elif total_referrals < 25:
		return 25, 250, 5000
	elif total_referrals < 50:
		return 50, 750, 15000
	else:
		return 0, 0, 0

async def check_and_award_referral_milestones(client, referrer_id: int, total_referrals: int) -> list[int]:
	user_doc = await get_user(referrer_id)
	if not user_doc:
		return []
	
	claimed = list(user_doc.get("claimed_referral_milestones", []))
	newly_claimed = []
	
	claimed_ints = []
	for c in claimed:
		try:
			claimed_ints.append(int(c))
		except (ValueError, TypeError):
			pass

	for milestone, rewards in REFERRAL_MILESTONES.items():
		if total_referrals >= milestone and milestone not in claimed_ints:
			hearts_reward = rewards["hearts"]
			eyes_reward = rewards["eyes"]
			milestone_str = str(milestone)

			from armada.database.users import users_collection
			update_res = await users_collection.update_one(
				{
					"$and": [
						{"$or": [{"user_id": referrer_id}, {"_id": referrer_id}]},
						{"claimed_referral_milestones": {"$nin": [milestone_str, milestone]}},
					]
				},
				{
					"$inc": {
						"hearts": hearts_reward,
						"eyes": eyes_reward,
						"balance": hearts_reward,
						"likes": hearts_reward
					},
					"$addToSet": {
						"claimed_referral_milestones": milestone_str
					}
				}
			)
			if not getattr(update_res, "modified_count", 0):
				continue

			from armada.database.system import increment_distributed_stats
			await increment_distributed_stats(hearts_reward, eyes_reward)
			
			newly_claimed.append(milestone)
			
			if client is not None:
				try:
					text = (
						"<b>⌈ 🎯 ᴍɪʟᴇsᴛᴏɴᴇ ᴜɴʟᴏᴄᴋᴇᴅ ⌋</b>\n\n"
						"<b>━━━━━━━━━━━━━━</b>\n\n"
						"🏆 <b>Referral Milestone Reached</b>\n\n"
						"You have successfully reached:\n\n"
						f"👥 Referrals : <b>{milestone}</b>\n\n"
						"<b>━━━━━━━━━━━━━━</b>\n\n"
						"🎁 <b>Bonus Rewards Added</b>\n\n"
						f"❤️ Likes : <b>+{hearts_reward:,}</b>\n"
						f"👀 Views : <b>+{eyes_reward:,}</b>\n\n"
						"<b>━━━━━━━━━━━━━━</b>\n\n"
						"🚀 Keep inviting friends to unlock even bigger rewards."
					)
					import os
					photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "milestone.jpg")
					await safe_send_photo(
						client,
						referrer_id,
						photo_path,
						caption=text,
						parse_mode=ParseMode.HTML
					)
				except Exception:
					logger.exception("Failed to send milestone unlocked notification to %s", referrer_id)
	
	return newly_claimed

async def build_referral_message(
	referred_user_id: int,
	hearts_reward: int,
	eyes_reward: int,
	referrer_hearts: int,
	referrer_eyes: int,
	total_referrals: int,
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

	next_target, _, _ = get_next_milestone_details(total_referrals)
	if next_target > 0:
		progress_line = f"👥 Referrals : <b>{total_referrals} / {next_target}</b>"
	else:
		progress_line = f"👥 Referrals : <b>{total_referrals}</b>"

	hook_text = get_milestone_hook(total_referrals)
	user_mention = f"<a href='tg://user?id={referred_user_id}'>{escape(display_name)}</a>"

	return (
		"<b>⌈ 👥 ʀᴇғᴇʀʀᴀʟ sᴜᴄᴄᴇss ⌋</b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		"🎉 <b>New Referral Joined</b>\n\n"
		f"👤 User : {user_mention}\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		"🎁 <b>Rewards Added</b>\n\n"
		f"❤️ Likes : <b>+{hearts_reward:,}</b>\n"
		f"👀 Views : <b>+{eyes_reward:,}</b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		"🎯 <b>Milestone Progress</b>\n\n"
		f"{progress_line}\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		"💰 <b>Your Balance</b>\n\n"
		f"❤️ Likes : <b>{referrer_hearts:,}</b>\n"
		f"👀 Views : <b>{referrer_eyes:,}</b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		f"{hook_text}"
	)


async def notify_referrer(
	client,
	referrer_id: int,
	referred_user_id: int,
	hearts_reward: int,
	eyes_reward: int,
	total_referrals: int,
	referrer_hearts: int,
	referrer_eyes: int,
) -> None:
	text = await build_referral_message(
		referred_user_id,
		hearts_reward,
		eyes_reward,
		referrer_hearts,
		referrer_eyes,
		total_referrals,
	)
	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "referred.png")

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

	# Fetch fresh updated referrer doc to get correct balance and referrals count
	updated_referrer_doc = await get_user(referrer_id)
	total_referrals = int((updated_referrer_doc or {}).get("total_referrals", (updated_referrer_doc or {}).get("referrals", 0)) or 0)
	referrer_hearts = int((updated_referrer_doc or {}).get("hearts", 0) or 0)
	referrer_eyes = int((updated_referrer_doc or {}).get("eyes", 0) or 0)

	# 4. Increment system stats for referrer's reward
	from armada.database.system import increment_distributed_stats
	await increment_distributed_stats(hearts_reward, eyes_reward)

	# 5. Notify referrer
	if client is not None:
		try:
			await notify_referrer(
				client,
				referrer_id,
				referred_user_id,
				hearts_reward,
				eyes_reward,
				total_referrals,
				referrer_hearts,
				referrer_eyes
			)
		except Exception:
			pass

		# 5.1 Check and award milestones
		try:
			await check_and_award_referral_milestones(client, referrer_id, total_referrals)
		except Exception:
			logger.exception("Failed to check and award referral milestones for user %s", referrer_id)

		# 5.2 Check and trigger tier upgrade on reaching withdrawal milestone
		try:
			await check_and_trigger_tier_upgrade(client, referrer_id, updated_referrer_doc)
		except Exception:
			logger.exception("Failed to check and trigger tier upgrade for user %s", referrer_id)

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
