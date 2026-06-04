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
from pyrogram.enums import ParseMode


@bot.on_message(filters.private & filters.regex(r"^⌈ 💰 ʙᴀʟᴀɴᴄᴇ ⌋$"))
async def nav_balance(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	user_doc = await get_user(int(user.id))
	hearts = int((user_doc or {}).get("hearts", 0) or 0)
	eyes = int((user_doc or {}).get("eyes", 0) or 0)
	referrals = int((user_doc or {}).get("total_referrals", (user_doc or {}).get("referrals", 0)) or 0)
	
	has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
	tier = "Tier 2" if has_withdrawn else "Tier 1"

	text = (
		"⌈ 💰 ʙᴀʟᴀɴᴄᴇ ⌋\n\n"
		f"<b>❤️ Hearts:</b> {hearts}\n"
		f"<b>👀 Eyes:</b> {eyes}\n\n"
		f"<b>🏅 Tier:</b> {tier}\n\n"
		f"<b>👥 Referrals:</b> {referrals}"
	)
	await message.reply(text, parse_mode=ParseMode.HTML)


@bot.on_message(filters.private & filters.regex(r"^⌈ 👥 ʀᴇғᴇʀʀᴀʟs ⌋$"))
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
	current_reward_text = f"+{hearts_reward} Hearts &amp; +{eyes_reward} Eyes per referral"
	
	text = (
		"⌈ 👥 ʀᴇғᴇʀʀᴀʟs ⌋\n\n"
		"<b>🔗 Referral Link</b>\n\n"
		f"<code>{referral_link}</code>\n\n"
		f"<b>👥 Total Referrals:</b> {referrals}\n\n"
		f"<b>❤️ Hearts Earned:</b> {hearts_earned}\n\n"
		f"<b>👀 Eyes Earned:</b> {eyes_earned}\n\n"
		f"<b>🎁 Current Reward:</b> {current_reward_text}"
	)
	await message.reply(text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


@bot.on_message(filters.private & filters.regex(r"^⌈ 🎲 ᴅᴀɪʟʏ ʙᴏɴᴜs ⌋$"))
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
				await message.reply(build_bonus_cooldown_message(remaining_seconds), parse_mode=ParseMode.HTML)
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
				await message.reply(build_bonus_cooldown_message(remaining_seconds), parse_mode=ParseMode.HTML)
				return

			new_hearts = int((claimed_user or {}).get("hearts", 0) or 0)
			new_eyes = int((claimed_user or {}).get("eyes", 0) or 0)
			text = build_bonus_result_message(roll, hearts_reward, eyes_reward, new_hearts, new_eyes)
			await message.reply(text, parse_mode=ParseMode.HTML)
		except Exception:
			logger.exception("Daily bonus flow failed for user=%s", user_id)
			await message.reply("⚠️ Daily Bonus is temporarily unavailable.")


@bot.on_message(filters.private & filters.regex(r"^⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋$"))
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
		"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
		f"<b>❤️ Current Hearts:</b> {hearts}\n"
		f"<b>👀 Current Eyes:</b> {eyes}\n\n"
		f"<b>📉 Minimum Hearts:</b> {req_hearts}\n"
		f"<b>📉 Minimum Eyes:</b> {req_eyes}\n\n"
		f"<b>🚦 Status:</b> {status}"
	)
	await message.reply(text, parse_mode=ParseMode.HTML)


@bot.on_message(filters.private & filters.regex(r"^⌈ 📸 ᴘʀᴏᴏғ ⌋$"))
async def nav_proof(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	text = (
		"⌈ 📸 ᴘʀᴏᴏғ ⌋\n\n"
		"Withdrawal proofs and payment proofs will appear here."
	)
	await message.reply(text, parse_mode=ParseMode.HTML)


@bot.on_message(filters.private & filters.regex(r"^⌈ 📊 sᴛᴀᴛs ⌋$"))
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
			"⌈ ⚙️ ᴇᴍᴘᴇʀᴏʀ sᴛᴀᴛs ⌋\n\n"
			f"<b>👥 Total Users:</b> {data['total_users']:,}\n\n"
			f"<b>🧍 Normal Users:</b> {data['normal_users']:,}\n\n"
			f"<b>⚡ Active Users:</b> {data['active_users']:,}\n\n"
			f"<b>👥 Total Referrals:</b> {data['total_referrals']:,}\n\n"
			f"<b>❤️ Hearts Distributed:</b> {data['hearts_distributed']:,}\n\n"
			f"<b>👀 Eyes Distributed:</b> {data['eyes_distributed']:,}\n\n"
			f"<b>🎲 Bonus Claims:</b> {data['bonus_claims']:,}\n\n"
			f"<b>💸 Total Withdrawals:</b> {data['total_withdrawals']:,}\n\n"
			f"<b>📈 Conversion Rate:</b> {data['conversion_rate']}%\n\n"
			f"<b>🕒 Uptime:</b> {uptime_days} Days"
		)
	else:
		data = await get_total_bot_stats()
		start_date = "02 Jun 2026"
		text = (
			"⌈ 📊 sᴛᴀᴛs ⌋\n\n"
			f"<b>👥 Total Users:</b> {data['total_users']:,}\n\n"
			f"<b>👥 Total Referrals:</b> {data['total_referrals']:,}\n\n"
			f"<b>❤️ Hearts Distributed:</b> {data['hearts_distributed']:,}\n\n"
			f"<b>👀 Eyes Distributed:</b> {data['eyes_distributed']:,}\n\n"
			f"<b>🎲 Bonus Claims:</b> {data['bonus_claims']:,}\n\n"
			f"<b>📅 Running Since:</b> {start_date}"
		)
	
	await message.reply(text, parse_mode=ParseMode.HTML)


@bot.on_message(filters.private & filters.regex(r"^⌈ ⚙️ ᴇᴍᴘᴇʀᴏʀ ᴘᴀɴᴇʟ ⌋$"))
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
		"⌈ ⚙️ ᴇᴍᴘᴇʀᴏʀ ᴘᴀɴᴇʟ ⌋\n\n"
		"Welcome to the management panel.\n"
		"Use the buttons below to manage bot configuration."
	)
	await message.reply(text, parse_mode=ParseMode.HTML, reply_markup=get_emperor_dashboard_keyboard())


@bot.on_message(filters.private & filters.regex(r"^⌈ ℹ️ ʜᴇʟᴘ ⌋$"))
async def nav_help(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	help_text = (
		"⌈ ℹ️ ʜᴇʟᴘ ⌋\n\n"
		"Welcome to Insta-Likez! Here you can earn Hearts and Eyes by inviting friends and claiming your daily bonus.\n\n"
		"Use the buttons on your keyboard to navigate.\n"
		"- <b>💰 Balance:</b> View your personal wallet details.\n"
		"- <b>👥 Referrals:</b> Get your referral link.\n"
		"- <b>🎲 Daily Bonus:</b> Claim free Hearts and Eyes every 24 hours.\n"
		"- <b>💸 Withdraw:</b> Access your withdrawal status.\n"
		"- <b>📊 Stats:</b> View platform statistics.\n"
		"- <b>📸 Proof:</b> Check out withdrawal proofs."
	)
	await message.reply(help_text, parse_mode=ParseMode.HTML)
