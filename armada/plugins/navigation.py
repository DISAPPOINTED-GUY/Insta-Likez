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
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from typing import cast, Any
from armada.plugins.start import _proofs_url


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
		"━━━━━━━━━━━━━━\n\n"
		"<b>💰 Current Balance</b>\n\n"
		f"❤️ Likes      {hearts:,}\n"
		f"👀 Views      {eyes:,}\n\n"
		f"🏅 Tier       {tier}\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>🎯 Withdrawal Progress</b>\n\n"
		f"❤️ Likes      {hearts:,} / {req_hearts:,}\n"
		f"👀 Views      {eyes:,} / {req_eyes:,}"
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
		"━━━━━━━━━━━━━━\n\n"
		"<b>👥 Referral Activity</b>\n\n"
		f"👥 Referrals      {referrals:,}\n"
		f"❤️ Likes Earned   {hearts_earned:,}\n"
		f"👀 Views Earned   {eyes_earned:,}\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>🎁 Current Reward</b>\n\n"
		f"❤️ +{hearts_reward:,} Likes\n"
		f"👀 +{eyes_reward:,} Views\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>🔗 Referral Link</b>\n\n"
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
			"━━━━━━━━━━━━━━\n\n"
			"💸 Withdrawal Status\n\n"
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
		eligible_texts.append("❤️ Likes Available")
	if eyes >= req_eyes:
		eligible_texts.append("👀 Views Available")

	if not eligible_texts:
		# Case 1: Neither eligible
		text = (
			"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"💸 Withdrawal Status\n\n"
			f"❤️ Likes      {hearts:,} / {req_hearts:,}\n"
			f"👀 Views      {eyes:,} / {req_eyes:,}\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"You are not eligible for withdrawal yet."
		)
		await message.reply(text, parse_mode=ParseMode.HTML)
		return

	# Case 2, 3, 4: Eligible
	avail_str = "\n".join(eligible_texts)
	text = (
		"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"💸 Available Withdrawals\n\n"
		f"{avail_str}\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Select a withdrawal option."
	)

	# Build keyboard
	buttons = []
	row = []
	if hearts >= req_hearts:
		row.append(InlineKeyboardButton("⌈ ❤️ ʟɪᴋᴇs ⌋", callback_data="withdraw:likes"))
	if eyes >= req_eyes:
		row.append(InlineKeyboardButton("⌈ 👀 ᴠɪᴇᴡs ⌋", callback_data="withdraw:views"))
	
	buttons.append(row)
	buttons.append([InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="close")])

	await message.reply(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(buttons))



@bot.on_message(filters.private & filters.regex(r"^⌈ 📸 ᴘʀᴏᴏғs ⌋$"))
async def nav_proof(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	text = (
		"⌈ 📸 ᴘʀᴏᴏғs ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"🛡 Verification Feed\n\n"
		"Recent completed withdrawals and delivery confirmations are published here.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Channel\n\n"
		f"{_proofs_url() or '@proof_channel'}"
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
		await message.reply(
			"⌈ 📊 ᴇᴍᴘᴇʀᴏʀ sᴛᴀᴛs ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"Select a category.",
			parse_mode=ParseMode.HTML,
			reply_markup=InlineKeyboardMarkup(
				[
					[
						InlineKeyboardButton("⌈ 🤖 ʙᴏᴛ ⌋", callback_data="stats:bot"),
						InlineKeyboardButton("⌈ ⚡ ᴘᴀɴᴇʟ ⌋", callback_data="stats:panel"),
					],
					[
						InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="close")
					]
				]
			),
		)
	else:
		data = await get_total_bot_stats()
		text = (
			"⌈ 📊 sᴛᴀᴛs ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			f"👥 Users        : {data['total_users']:,}\n"
			f"👥 Referrals    : {data['total_referrals']:,}\n\n"
			"━━━━━━━━━━━━━━\n\n"
			f"❤️ Likes        : {data['hearts_distributed']:,}\n"
			f"👀 Views        : {data['eyes_distributed']:,}\n\n"
			"━━━━━━━━━━━━━━\n\n"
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
		"━━━━━━━━━━━━━━\n\n"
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
		"━━━━━━━━━━━━━━\n\n"
		"🎲 Daily Bonus\n"
		"Claim rewards every 24 hours.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"👥 Referrals\n"
		"Invite users and earn rewards.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"💸 Withdraw\n"
		"Reach the required thresholds."
	)
	await message.reply(help_text, parse_mode=ParseMode.HTML)
