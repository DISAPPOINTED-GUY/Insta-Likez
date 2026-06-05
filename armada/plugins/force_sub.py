from armada.__init__ import bot, filters, logger
from armada.database.forcesub_channels import record_pending_request
from armada.database.referrals import finalize_pending_referral
from armada.database.users import add_user, get_user, update_last_active
from armada.utils.force_sub import clear_force_sub_prompt, send_force_sub_prompt, verify_force_sub_channels
from armada.utils.message_safe import safe_send_photo


@bot.on_chat_join_request()
async def cache_join_request(client, join_request) -> None:
	user = getattr(join_request, "from_user", None)
	chat = getattr(join_request, "chat", None)
	if not user or not chat:
		return

	try:
		user_id = int(user.id)
		channel_id = int(chat.id)
		await record_pending_request(user_id, channel_id)
		logger.info("[FORCE_SUB] cached join request user=%s channel=%s", user_id, channel_id)
	except Exception:
		logger.exception("[FORCE_SUB] failed to cache join request")


@bot.on_callback_query(filters.regex(r"^verify_force_sub$"))
async def verify_force_sub_callback(client, query) -> None:
	user = getattr(query, "from_user", None)
	if not user:
		return

	user_id = int(user.id)
	await add_user(user_id)
	await update_last_active(user_id)

	verified, reason, channel_id = await verify_force_sub_channels(client, user_id)
	if not verified:
		if reason == "MISSING_EVIDENCE":
			alert = "Join-request evidence is missing. Request access to every required channel first."
		else:
			alert = "You still need to join all required channels."
		logger.info("[FORCE_SUB] verification denied user=%s reason=%s channel=%s", user_id, reason, channel_id)
		await query.answer(alert, show_alert=True)
		await send_force_sub_prompt(client, query)
		return

	try:
		res = await finalize_pending_referral(user_id, client=client)
		if isinstance(res, dict) and res.get("welcome_claimed"):
			from armada.database.referrals import send_welcome_bonus_screen
			await send_welcome_bonus_screen(client, user_id)
	except Exception:
		logger.exception("[FORCE_SUB] failed to finalize pending referral user=%s", user_id)

	await clear_force_sub_prompt(user_id)
	await query.answer("Verification successful.")

	try:
		await query.message.delete()
	except Exception:
		pass

	from armada.utils.keyboards import get_persistent_keyboard
	from armada.utils.auth import is_emperor
	from pyrogram.enums import ParseMode
	from armada.utils.proofs import get_proof_channel_link
	from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton

	url, button_text = await get_proof_channel_link()
	main_text = (
		"⌈ ⚡ ғʀᴇᴇ ɪɴsᴛᴀ ʟɪᴋᴇs & ᴠɪᴇᴡs ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>👋 Welcome to Insta-Likez.</b>\n\n"
		"❤️ Earn Free Likes & Views for your Instagram account.\n\n"
		"🎲 Complete daily activities and claim rewards.\n"
		"👥 Invite friends and earn bonus Likes & Views.\n"
		"🎁 Redeem giveaway keys and special rewards.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>💸 Withdraw Likes & Views directly from your balance once eligible.</b>"
	)
	
	markup = None
	if url:
		main_text += (
			"\n\n━━━━━━━━━━━━━━\n\n"
			"📸 Recent withdrawals and delivery confirmations are published in our proof channel."
		)
		markup = InlineKeyboardMarkup([[InlineKeyboardButton(button_text, url=url)]])

	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "start_banner.png")

	await safe_send_photo(
		client,
		user_id,
		photo_path,
		caption=main_text,
		parse_mode=ParseMode.HTML,
		reply_markup=markup
	)
	await client.send_message(
		user_id,
		"<b>🎯 Choose an option below.</b>",
		parse_mode=ParseMode.HTML,
		reply_markup=get_persistent_keyboard(await is_emperor(user_id))
	)
