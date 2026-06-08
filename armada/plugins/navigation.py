import asyncio
from armada.__init__ import bot, filters, logger
from armada.database.users import get_user
from armada.utils.message_safe import safe_reply_photo, safe_edit_message_media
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

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, message.chat.id)

	user_doc = await get_user(int(user.id))
	hearts = int((user_doc or {}).get("hearts", 0) or 0)
	eyes = int((user_doc or {}).get("eyes", 0) or 0)
	
	has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
	tier = 2 if has_withdrawn else 1
	req_hearts = 100 if has_withdrawn else 50
	req_eyes = 1000 if has_withdrawn else 500

	text = (
		"⌈ 💰 ʙᴀʟᴀɴᴄᴇ ⌋\n\n"
		"<b>💰 Current Balance</b>\n"
		f"<b>❤️ Likes : {hearts:,}</b>\n"
		f"<b>👀 Views : {eyes:,}</b>\n"
		f"<b>🏅 Tier : {tier}</b>\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>🎯 Withdrawal Progress</b>\n"
		f"<b>❤️ Likes : {hearts:,}</b> / <b>{req_hearts:,}</b>\n"
		f"<b>👀 Views : {eyes:,}</b> / <b>{req_eyes:,}</b>"
	)
	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "balance.png")
	await safe_reply_photo(message, photo_path, caption=text)


async def _build_referrals_page_text(client, user_id: int, user_doc: dict) -> str:
	bot_username = await _get_bot_username(client)
	referral_link = f"https://t.me/{bot_username}?start={user_id}" if bot_username else ""
	referrals = int((user_doc or {}).get("total_referrals", (user_doc or {}).get("referrals", 0)) or 0)
	
	from armada.database.referrals import REFERRAL_RECORDS_COLLECTION, get_referral_reward, get_next_milestone_details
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
	next_target, milestone_hearts, milestone_eyes = get_next_milestone_details(referrals)
	
	text = (
		"<b>⌈ 👥 ʀᴇғᴇʀʀᴀʟs ⌋</b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		"<b>🚀 Referral Activity</b>\n\n"
		f"👥 Referrals : <b>{referrals:,}</b>\n\n"
		f"❤️ Likes Earned : <b>{hearts_earned:,}</b>\n"
		f"👀 Views Earned : <b>{eyes_earned:,}</b>\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
		"<b>🎁 Referral Reward</b>\n\n"
		f"❤️ Likes : <b>+{hearts_reward:,}</b>\n"
		f"👀 Views : <b>+{eyes_reward:,}</b>\n\n"
		"Per successful referral.\n\n"
		"<b>━━━━━━━━━━━━━━</b>\n\n"
	)
	
	if next_target > 0:
		text += (
			"<b>🎯 Next Milestone</b>\n\n"
			f"👥 Progress : <b>{referrals} / {next_target}</b>\n\n"
			f"❤️ Bonus : <b>+{milestone_hearts:,}</b>\n"
			f"👀 Bonus : <b>+{milestone_eyes:,}</b>\n\n"
			"<b>━━━━━━━━━━━━━━</b>\n\n"
		)
		
	text += (
		"<b>🔗 Referral Link</b>\n\n"
		f"<code>{referral_link}</code>"
	)
	return text


@bot.on_message(filters.private & filters.regex(r"^⌈ 👥 ʀᴇғᴇʀʀᴀʟs ⌋$"))
async def nav_referrals(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, message.chat.id)

	user_id = int(user.id)
	user_doc = await get_user(user_id)
	
	text = await _build_referrals_page_text(client, user_id, user_doc)
	
	import os
	from armada.utils.ui_labels import BTN_CLOSE
	
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "referral_program.png")
	
	markup = InlineKeyboardMarkup([
		[InlineKeyboardButton("⌈ 🏆 ᴍɪʟᴇsᴛᴏɴᴇs ⌋", callback_data="referrals:milestones")],
		[InlineKeyboardButton(BTN_CLOSE, callback_data="close")]
	])
	
	await safe_reply_photo(message, photo_path, caption=text, reply_markup=markup)


@bot.on_callback_query(filters.regex(r"^referrals:(main|milestones)$"))
async def referrals_navigation_callback(client, callback_query):
	user = getattr(callback_query, "from_user", None)
	if not user:
		await callback_query.answer()
		return
	if not await enforce_access(client, callback_query):
		return

	user_id = int(user.id)
	action = callback_query.matches[0].group(1)
	
	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "referral_program.png")

	if action == "milestones":
		milestones_text = (
			"<b>⌈ 🏆 ᴍɪʟᴇsᴛᴏɴᴇs ⌋</b>\n\n"
			"<b>━━━━━━━━━━━━━━</b>\n\n"
			"<b>🏆 Referral Milestones</b>\n\n"
			"<b>👥 5 Referrals</b>\n\n"
			"❤️ Likes : <b>+25</b>\n"
			"👀 Views : <b>+500</b>\n\n"
			"<b>━━━━━━━━━━━━━━</b>\n\n"
			"<b>👥 10 Referrals</b>\n\n"
			"❤️ Likes : <b>+75</b>\n"
			"👀 Views : <b>+1,500</b>\n\n"
			"<b>━━━━━━━━━━━━━━</b>\n\n"
			"<b>👥 25 Referrals</b>\n\n"
			"❤️ Likes : <b>+250</b>\n"
			"👀 Views : <b>+5,000</b>\n\n"
			"<b>━━━━━━━━━━━━━━</b>\n\n"
			"<b>👥 50 Referrals</b>\n\n"
			"❤️ Likes : <b>+750</b>\n"
			"👀 Views : <b>+15,000</b>"
		)
		from armada.utils.ui_labels import BTN_BACK, BTN_CLOSE
		markup = InlineKeyboardMarkup([
			[
				InlineKeyboardButton(BTN_BACK, callback_data="referrals:main"),
				InlineKeyboardButton(BTN_CLOSE, callback_data="close")
			]
		])
		await safe_edit_message_media(callback_query.message, photo_path, caption=milestones_text, reply_markup=markup)
		await callback_query.answer()
	else:
		user_doc = await get_user(user_id)
		text = await _build_referrals_page_text(client, user_id, user_doc)
		from armada.utils.ui_labels import BTN_CLOSE
		markup = InlineKeyboardMarkup([
			[InlineKeyboardButton("⌈ 🏆 ᴍɪʟᴇsᴛᴏɴᴇs ⌋", callback_data="referrals:milestones")],
			[InlineKeyboardButton(BTN_CLOSE, callback_data="close")]
		])
		await safe_edit_message_media(callback_query.message, photo_path, caption=text, reply_markup=markup)
		await callback_query.answer()


@bot.on_message(filters.private & filters.regex(r"^⌈ 🎲 ᴅᴀɪʟʏ ʙᴏɴᴜs ⌋$"))
async def nav_daily_bonus(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	user_id = int(user.id)
	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, user_id, 0.5)

	async with bonus_claim_guard(user_id):
		try:
			user_doc = await get_user(user_id)
			streak = int((user_doc or {}).get("daily_streak", 0) or 0)
			remaining_seconds = get_daily_bonus_remaining_seconds((user_doc or {}).get("last_bonus_claim"))
			if remaining_seconds > 0:
				await message.reply(build_bonus_cooldown_message(remaining_seconds, streak), parse_mode=ParseMode.HTML)
				return

			dice_message = await client.send_dice(chat_id=user_id, emoji="🎲")
			roll = int(getattr(getattr(dice_message, "dice", None), "value", 0) or 0)
			hearts_reward, eyes_reward = get_bonus_reward(roll)
			
			# Wait for dice animation to complete rolling (3.5s wait + 1.0s typing)
			await asyncio.sleep(3.5)
			await pulse_ui(client, user_id, 1.0)
			
			if hearts_reward <= 0:
				await message.reply("⚠️ Daily Bonus could not be processed.")
				return

			if roll == JACKPOT_ROLL:
				await send_bonus_jackpot_reaction(client, user_id, int(getattr(dice_message, "id", 0) or 0))

			claimed_user = await claim_daily_bonus(user_id, roll, client=client)
			if not claimed_user:
				latest_user = await get_user(user_id)
				remaining_seconds = get_daily_bonus_remaining_seconds((latest_user or {}).get("last_bonus_claim"))
				latest_streak = int((latest_user or {}).get("daily_streak", 0) or 0)
				await message.reply(build_bonus_cooldown_message(remaining_seconds, latest_streak), parse_mode=ParseMode.HTML)
				return

			new_hearts = int((claimed_user or {}).get("hearts", 0) or 0)
			new_eyes = int((claimed_user or {}).get("eyes", 0) or 0)
			new_streak = int((claimed_user or {}).get("daily_streak", 0) or 0)
			text = build_bonus_result_message(roll, hearts_reward, eyes_reward, new_hearts, new_eyes, new_streak)
			
			import os
			if roll == JACKPOT_ROLL:
				photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "jackpot.jpg")
			else:
				photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "daily_bonus.png")
				
			await safe_reply_photo(message, photo_path, caption=text)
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

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, message.chat.id)

	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "choose_order.png")

	from armada.__init__ import WITHDRAWALS_ENABLED
	if not WITHDRAWALS_ENABLED:
		text = (
			"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
			"<b>⚠️ Withdrawals Disabled</b>\n"
			"Withdrawals are temporarily unavailable.\n"
			"<i>Please try again later.</i>"
		)
		await safe_reply_photo(message, photo_path, caption=text)
		return

	user_doc = await get_user(int(user.id))
	hearts = int((user_doc or {}).get("hearts", 0) or 0)
	eyes = int((user_doc or {}).get("eyes", 0) or 0)
	
	has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
	
	# Check if user is a daily bonus farmer (claims > 0, referrals < 3) and this is a subsequent withdrawal
	total_bonus_claims = int((user_doc or {}).get("total_bonus_claims", 0) or 0)
	total_referrals = int((user_doc or {}).get("total_referrals", (user_doc or {}).get("referrals", 0)) or 0)
	if has_withdrawn and total_bonus_claims > 0 and total_referrals < 3:
		text = (
			"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
			"<b>⚠️ Withdrawal Blocked</b>\n\n"
			"Subsequent withdrawals for accounts utilizing the Daily Bonus require a minimum of 3 referrals.\n\n"
			"━━━━━━━━━━━━━━\n\n"
			f"👥 Referrals : <b>{total_referrals} / 3</b>\n\n"
			"<i>Please invite at least 3 friends using your referral link to unlock withdrawals.</i>"
		)
		markup = InlineKeyboardMarkup([[InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="close")]])
		await safe_reply_photo(message, photo_path, caption=text, reply_markup=markup)
		return

	req_hearts = 100 if has_withdrawn else 50
	req_eyes = 1000 if has_withdrawn else 500
	
	eligible_texts = []
	if hearts >= req_hearts:
		eligible_texts.append("❤️ Likes Available")
	if eyes >= req_eyes:
		eligible_texts.append("👀 Views Available")

	from armada.utils.proofs import get_proof_channel_link
	url, button_text = await get_proof_channel_link()

	if not eligible_texts:
		# Case 1: Neither eligible
		text = (
			"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
			"<b>🎯 Withdrawal Progress</b>\n"
			f"❤️ Likes : <b>{hearts:,}</b> / <b>{req_hearts:,}</b>\n"
			f"👀 Views : <b>{eyes:,}</b> / <b>{req_eyes:,}</b>\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"<i>Keep earning to unlock withdrawals.</i>"
		)
		markup = None
		if url:
			text += (
				"\n\n━━━━━━━━━━━━━━\n\n"
				"<b>📸 Need verification?</b>\n\n"
				"Recent completed withdrawals are available in the proof channel."
			)
			markup = InlineKeyboardMarkup([[InlineKeyboardButton(button_text, url=url)]])
		await safe_reply_photo(message, photo_path, caption=text, reply_markup=markup)
		return

	# Case 2, 3, 4: Eligible
	avail_str = "\n".join(eligible_texts)
	text = (
		"⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋\n\n"
		"<b>✅ Ready to Withdraw</b>\n"
		f"{avail_str}\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<i>Select a withdrawal option below.</i>"
	)
	if url:
		text += (
			"\n\n━━━━━━━━━━━━━━\n\n"
			"<b>📸 Need verification?</b>\n\n"
			"Recent completed withdrawals are available in the proof channel."
		)

	# Build keyboard
	buttons = []
	row = []
	if hearts >= req_hearts:
		row.append(InlineKeyboardButton("⌈ ❤️ ʟɪᴋᴇs ⌋", callback_data="withdraw:likes"))
	if eyes >= req_eyes:
		row.append(InlineKeyboardButton("⌈ 👀 ᴠɪᴇᴡs ⌋", callback_data="withdraw:views"))
	
	buttons.append(row)
	if url:
		buttons.append([InlineKeyboardButton(button_text, url=url)])
	buttons.append([InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="close")])

	await safe_reply_photo(message, photo_path, caption=text, reply_markup=InlineKeyboardMarkup(buttons))



@bot.on_message(filters.private & filters.regex(r"^⌈ 📸 ᴘʀᴏᴏғs ⌋$"))
async def nav_proof(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	text = (
		"⌈ 📸 ᴘʀᴏᴏғs ⌋\n\n"
		"<b>🛡 Verification Feed</b>\n"
		"Recent completed withdrawals are published here.\n\n"
		"━━━━━━━━━━━━━━\n\n"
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

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, message.chat.id)

	user_id = int(user.id)
	
	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "stats.png")

	if await is_emperor(user_id):
		await safe_reply_photo(
			message,
			photo_path,
			caption=(
				"⌈ 📊 ᴇᴍᴘᴇʀᴏʀ sᴛᴀᴛs ⌋\n\n"
				"━━━━━━━━━━━━━━\n\n"
				"<b>Select a category.</b>"
			),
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
		from armada.utils.formatters import format_total_bot_stats
		text = format_total_bot_stats(data)
		await safe_reply_photo(message, photo_path, caption=text)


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
		"<b>⚙️ Management Panel</b>\n"
		"<i>Use the buttons below to manage bot configuration.</i>"
	)
	await message.reply(text, parse_mode=ParseMode.HTML, reply_markup=get_emperor_dashboard_keyboard())


@bot.on_message(filters.private & filters.regex(r"^⌈ ℹ️ ʜᴇʟᴘ ⌋$"))
async def nav_help(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, message.chat.id)

	help_text = (
		"⌈ ℹ️ ʜᴇʟᴘ ⌋\n\n"
		"<b>🎲 Daily Bonus</b>\n"
		"Claim free Likes and Views every 24 hours.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>👥 Referrals</b>\n"
		"Invite friends and earn bonus Likes and Views.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>💸 Withdraw</b>\n"
		"Exchange your balance for Instagram Likes and Views."
	)
	
	from armada.utils.proofs import get_proof_channel_link
	url, button_text = await get_proof_channel_link()
	markup = None
	if url:
		help_text += (
			"\n\n━━━━━━━━━━━━━━\n\n"
			"<b>📸 Proof Channel</b>\n\n"
			"View completed withdrawals and delivery confirmations."
		)
		markup = InlineKeyboardMarkup([[InlineKeyboardButton(button_text, url=url)]])

	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "start_banner.png")
	await safe_reply_photo(message, photo_path, caption=help_text, reply_markup=markup)
