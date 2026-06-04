import asyncio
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
	
	has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
	tier = 2 if has_withdrawn else 1
	req_hearts = 100 if has_withdrawn else 50
	req_eyes = 1000 if has_withdrawn else 500

	text = (
		"⌈ 💰 ʙᴀʟᴀɴᴄᴇ ⌋\n\n"
		f"❤️ Hearts : {hearts}\n"
		f"👀 Eyes   : {eyes}\n\n"
		f"🏅 Tier   : {tier}\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"💸 Withdraw Progress\n\n"
		f"Hearts : {hearts} / {req_hearts}\n"
		f"Eyes   : {eyes} / {req_eyes}"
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

	text = (
		"⌈ 👥 ʀᴇғᴇʀʀᴀʟs ⌋\n\n"
		"🎯 Progress\n\n"
		f"├ Referrals: {referrals}\n"
		f"├ Hearts Earned: {hearts_earned} ❤️\n"
		f"└ Eyes Earned: {eyes_earned} 👀\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"🎁 Rewards\n\n"
		f"+{hearts_reward} ❤️ Hearts\n"
		f"+{eyes_reward} 👀 Eyes\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"🔗 Referral Link\n\n"
		f"<code>{referral_link}</code>"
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
			
			# Wait for dice animation to complete rolling
			await asyncio.sleep(4.5)
			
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

	from armada.__init__ import WITHDRAWALS_ENABLED
	if not WITHDRAWALS_ENABLED:
		text = (
			"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
			"💸 Withdrawal Status\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"⚠️ <b>Withdrawals are temporarily disabled.</b>\n"
			"Please contact support or try again later."
		)
		await message.reply(text, parse_mode=ParseMode.HTML)
		return

	user_doc = await get_user(int(user.id))
	hearts = int((user_doc or {}).get("hearts", 0) or 0)
	eyes = int((user_doc or {}).get("eyes", 0) or 0)
	
	has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
	
	req_hearts = 100 if has_withdrawn else 50
	req_eyes = 1000 if has_withdrawn else 500
	
	eligible_texts = []
	if hearts >= req_hearts:
		eligible_texts.append("❤️ Hearts Available")
	if eyes >= req_eyes:
		eligible_texts.append("👀 Eyes Available")

	if not eligible_texts:
		# Case 1: Neither eligible
		text = (
			"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
			"💸 Withdrawal Status\n\n"
			f"❤️ Hearts : {hearts} / {req_hearts}\n"
			f"👀 Eyes   : {eyes} / {req_eyes}\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"You are not eligible for withdrawal yet."
		)
		await message.reply(text, parse_mode=ParseMode.HTML)
		return

	# Case 2, 3, 4: Eligible
	avail_str = "\n".join(eligible_texts)
	text = (
		"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
		"💸 Available Withdrawals\n\n"
		f"{avail_str}\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Select a withdrawal option."
	)

	# Build keyboard
	buttons = []
	row = []
	if hearts >= req_hearts:
		row.append(InlineKeyboardButton("⌈ ❤️ ʜᴇᴀʀᴛs ⌋", callback_data="withdraw:likes"))
	if eyes >= req_eyes:
		row.append(InlineKeyboardButton("⌈ 👀 ᴇʏᴇs ⌋", callback_data="withdraw:views"))
	
	buttons.append(row)
	buttons.append([InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="close")])

	from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
	await message.reply(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(buttons))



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
			f"👥 Total Users   : {data['total_users']:,}\n"
			f"🧍 Normal Users  : {data['normal_users']:,}\n"
			f"⚡ Active Users  : {data['active_users']:,}\n\n"
			f"👥 Referrals     : {data['total_referrals']:,}\n\n"
			f"❤️ Distributed   : {data['hearts_distributed']:,}\n"
			f"👀 Distributed   : {data['eyes_distributed']:,}\n\n"
			f"🎲 Bonus Claims  : {data['bonus_claims']:,}\n"
			f"💸 Withdrawals   : {data['total_withdrawals']:,}\n\n"
			"━━━━━━━━━━━━━━\n\n"
			f"📈 Conversion    : {data['conversion_rate']}%\n"
			f"🕒 Uptime        : {uptime_days} Days"
		)
	else:
		data = await get_total_bot_stats()
		text = (
			"⌈ 📊 sᴛᴀᴛs ⌋\n\n"
			f"👥 Users        : {data['total_users']:,}\n"
			f"👥 Referrals    : {data['total_referrals']:,}\n\n"
			f"❤️ Distributed : {data['hearts_distributed']:,}\n"
			f"👀 Distributed : {data['eyes_distributed']:,}\n\n"
			f"🎲 Bonus Claims : {data['bonus_claims']:,}"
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
		"🎲 Daily Bonus\n"
		"Claim rewards every 24 hours.\n\n"
		"👥 Referrals\n"
		"Invite users and earn rewards.\n\n"
		"💸 Withdraw\n"
		"Reach the required thresholds."
	)
	await message.reply(help_text, parse_mode=ParseMode.HTML)
