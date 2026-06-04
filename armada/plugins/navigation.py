from armada.__init__ import bot, filters, logger
from armada.database.users import get_user
from armada.database.daily_bonus import (
	bonus_claim_guard,
	build_bonus_cooldown_message,
	build_bonus_result_message,
	claim_daily_bonus,
	get_bonus_reward,
	get_daily_bonus_remaining_seconds,
	JACKPOT_ROLL,
	send_bonus_jackpot_reaction,
)
from armada.utils.access_gate import enforce_access
from armada.plugins.start import _get_bot_username
from armada.utils.auth import is_emperor
from armada.utils.keyboards import get_emperor_dashboard_keyboard
from armada.utils.stats_helper import get_total_bot_stats, get_emperor_stats
from datetime import datetime


@bot.on_message(filters.private & filters.regex("^💰 Balance$"))
async def nav_balance(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	user_doc = await get_user(int(user.id))
	hearts = int((user_doc or {}).get("hearts", 0) or 0)
	eyes = int((user_doc or {}).get("eyes", 0) or 0)
	
	has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
	tier = "Tier 2" if has_withdrawn else "Tier 1"

	text = (
		"💰 **Wallet**\n\n"
		f"❤️ Hearts: {hearts}\n\n"
		f"👀 Eyes: {eyes}\n\n"
		"🏅 **Tier**:\n"
		f"{tier}"
	)
	await message.reply(text)


@bot.on_message(filters.private & filters.regex("^👥 Referrals$"))
async def nav_referrals(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	user_id = int(user.id)
	user_doc = await get_user(user_id)
	bot_username = await _get_bot_username(client)
	referral_link = f"https://t.me/{bot_username}?start={user_id}" if bot_username else ""
	referrals = int((user_doc or {}).get("total_referrals", (user_doc or {}).get("referrals", 0)) or 0)
	
	from armada.database.referrals import REFERRAL_RECORDS_COLLECTION, get_referral_reward
	cursor = REFERRAL_RECORDS_COLLECTION.aggregate([
		{"$match": {"referrer_id": int(user_id)}},
		{"$group": {
			"_id": None,
			"total_hearts": {"$sum": "$reward"},
		}}
	])
	res = await cursor.to_list(1)
	hearts_earned = res[0]["total_hearts"] if res else 0
	eyes_earned = hearts_earned * 10
	
	hearts_reward, eyes_reward = get_referral_reward(user_doc)
	current_reward_text = f"+{hearts_reward} Hearts & +{eyes_reward} Eyes per referral"
	
	text = (
		"👥 **Referral Center**\n\n"
		"🔗 Referral Link:\n"
		f"{referral_link}\n\n"
		"👥 Total Referrals:\n"
		f"{referrals}\n\n"
		"❤️ Total Hearts Earned:\n"
		f"{hearts_earned} Hearts\n\n"
		"👀 Total Eyes Earned:\n"
		f"{eyes_earned} Eyes\n\n"
		"🎁 Current Reward:\n"
		f"{current_reward_text}"
	)
	await message.reply(text, disable_web_page_preview=True)


@bot.on_message(filters.private & filters.regex("^🎲 Daily Bonus$"))
async def nav_daily_bonus(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	user_id = int(user.id)
	async with bonus_claim_guard(user_id):
		try:
			user_doc = await get_user(user_id)
			remaining_seconds = get_daily_bonus_remaining_seconds((user_doc or {}).get("last_bonus_claim"))
			if remaining_seconds > 0:
				await message.reply(build_bonus_cooldown_message(remaining_seconds))
				return

			dice_message = await client.send_dice(chat_id=user_id, emoji="🎲")
			roll = int(getattr(getattr(dice_message, "dice", None), "value", 0) or 0)
			hearts_reward, eyes_reward = get_bonus_reward(roll)
			if hearts_reward <= 0:
				await message.reply("⚠️ Daily Bonus could not be processed.")
				return

			if roll == JACKPOT_ROLL:
				await send_bonus_jackpot_reaction(client, user_id, int(getattr(dice_message, "id", 0) or 0))

			claimed_user = await claim_daily_bonus(user_id, roll)
			if not claimed_user:
				latest_user = await get_user(user_id)
				remaining_seconds = get_daily_bonus_remaining_seconds((latest_user or {}).get("last_bonus_claim"))
				await message.reply(build_bonus_cooldown_message(remaining_seconds))
				return

			new_hearts = int((claimed_user or {}).get("hearts", 0) or 0)
			new_eyes = int((claimed_user or {}).get("eyes", 0) or 0)
			text = build_bonus_result_message(roll, hearts_reward, eyes_reward, new_hearts, new_eyes)
			await message.reply(text)
		except Exception:
			logger.exception("Daily bonus flow failed for user=%s", user_id)
			await message.reply("⚠️ Daily Bonus is temporarily unavailable.")


@bot.on_message(filters.private & filters.regex("^💸 Withdraw$"))
async def nav_withdraw(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	user_doc = await get_user(int(user.id))
	hearts = int((user_doc or {}).get("hearts", 0) or 0)
	eyes = int((user_doc or {}).get("eyes", 0) or 0)
	
	has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
	
	req_hearts = 100 if has_withdrawn else 50
	req_eyes = 1000 if has_withdrawn else 500
	
	is_eligible = (hearts >= req_hearts and eyes >= req_eyes)
	status = "Eligible" if is_eligible else "Not Eligible"

	text = (
		"💸 **Withdraw**\n\n"
		"❤️ Current Balance:\n"
		f"{hearts} Hearts\n\n"
		"👀 Current Eyes:\n"
		f"{eyes} Eyes\n\n"
		"Minimum Withdrawal:\n"
		f"{req_hearts} Hearts\n"
		f"{req_eyes} Eyes\n\n"
		"Status:\n"
		f"{status}"
	)
	await message.reply(text)


@bot.on_message(filters.private & filters.regex("^📸 Proof$"))
async def nav_proof(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	text = (
		"📸 **Proof Center**\n\n"
		"Withdrawal proofs and payment proofs will appear here."
	)
	await message.reply(text)


@bot.on_message(filters.private & filters.regex("^📊 Stats$"))
async def nav_stats(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	user_id = int(user.id)
	
	if await is_emperor(user_id):
		data = await get_emperor_stats()
		uptime_days = data["uptime"] // 86400
		text = (
			"📊 **Empire Statistics**\n\n"
			"👥 Total Users:\n"
			f"{data['active_users']:,}\n\n"
			"👥 Total Referrals:\n"
			f"{data['total_referrals']:,}\n\n"
			"❤️ Hearts Distributed:\n"
			f"{data['hearts_distributed']:,}\n\n"
			"👀 Eyes Distributed:\n"
			f"{data['eyes_distributed']:,}\n\n"
			"🎲 Bonus Claims:\n"
			f"{data['bonus_claims']:,}\n\n"
			"📦 Total Orders:\n"
			f"{data['total_orders']:,}\n\n"
			"❤️ Total Likes Ordered:\n"
			f"{data['likes_ordered']:,}\n\n"
			"💸 Total Withdrawals:\n"
			f"{data['total_withdrawals']:,}\n\n"
			"💰 Total Withdrawal Value:\n"
			f"₹{data['total_withdrawal_value']:,}\n\n"
			"📈 Conversion Rate:\n"
			f"{data['conversion_rate']}%\n\n"
			"🕒 Uptime:\n"
			f"{uptime_days} Days"
		)
	else:
		data = await get_total_bot_stats()
		start_date = "02 Jun 2026"
		text = (
			"📊 **Community Statistics**\n\n"
			"👥 Total Users:\n"
			f"{data['total_users']:,}\n\n"
			"👥 Total Referrals:\n"
			f"{data['total_referrals']:,}\n\n"
			"❤️ Hearts Distributed:\n"
			f"{data['hearts_distributed']:,}\n\n"
			"👀 Eyes Distributed:\n"
			f"{data['eyes_distributed']:,}\n\n"
			"🎲 Bonus Claims:\n"
			f"{data['bonus_claims']:,}\n\n"
			"📅 Running Since:\n"
			f"{start_date}"
		)
	
	await message.reply(text)


@bot.on_message(filters.private & filters.regex("^⚙️ Emperor Panel$"))
async def nav_emperor_panel(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	user_id = int(user.id)
	if not await is_emperor(user_id):
		return

	text = (
		"⚙️ **Emperor Panel**\n\n"
		"Welcome to the management panel.\n"
		"Use the buttons below to manage bot configuration."
	)
	await message.reply(text, reply_markup=get_emperor_dashboard_keyboard())


@bot.on_message(filters.private & filters.regex("^ℹ️ Help$"))
async def nav_help(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	help_text = (
		"ℹ️ **Help & Information**\n\n"
		"Welcome to Insta-Likez! Here you can earn Hearts and Eyes by inviting friends and claiming your daily bonus.\n\n"
		"Use the buttons on your keyboard to navigate.\n"
		"- **💰 Balance**: View your personal wallet details.\n"
		"- **👥 Referrals**: Get your referral link.\n"
		"- **🎲 Daily Bonus**: Claim free Hearts and Eyes every 24 hours.\n"
		"- **💸 Withdraw**: Access your withdrawal status.\n"
		"- **📊 Stats**: View platform statistics.\n"
		"- **📸 Proof**: Check out withdrawal proofs."
	)
	await message.reply(help_text)
