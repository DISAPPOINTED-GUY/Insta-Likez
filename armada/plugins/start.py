import os

from armada.__init__ import InlineKeyboardButton, InlineKeyboardMarkup, bot, filters, logger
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
from armada.database.referrals import finalize_pending_referral, save_referral_intent
from armada.database.users import add_user, get_user, update_last_active
from armada.utils.access_gate import enforce_access
from armada.utils.auth import is_emperor
from armada.utils.force_sub import check_force_sub, clear_force_sub_prompt, send_force_sub_prompt
from armada.utils.keyboards import get_back_keyboard, get_dashboard_keyboard, get_persistent_keyboard
from armada.utils.message_safe import safe_reply_photo

_PROOFS_URL_ENV_KEYS = ("PROOFS_CHANNEL_URL", "WITHDRAWAL_PROOFS_URL", "PROOFS_URL")





async def _ensure_user(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return None, False

	user_id = int(user.id)
	first_name = getattr(user, "first_name", None)
	last_name = getattr(user, "last_name", None)
	username = getattr(user, "username", None)

	existing_user = await get_user(user_id)
	is_new = (existing_user is None)

	await add_user(user_id, first_name=first_name, last_name=last_name, username=username)
	await update_last_active(user_id)
	return await get_user(user_id), is_new


async def _get_bot_username(client) -> str:
	try:
		me = await client.get_me()
		return str(getattr(me, "username", "") or "")
	except Exception:
		return ""





def _proofs_url() -> str:
	for env_key in _PROOFS_URL_ENV_KEYS:
		value = os.getenv(env_key)
		if value:
			return str(value).strip()
	return ""


@bot.on_message(filters.private & filters.command("start"))
async def start_command(client, message):
	logger.info(
		"[CMD] /start user=%s chat=%s",
		getattr(getattr(message, "from_user", None), "id", None),
		getattr(getattr(message, "chat", None), "id", None),
	)
	user_doc, is_new_user = await _ensure_user(client, message)

	command = list(getattr(message, "command", None) or [])
	user_id = int(getattr(getattr(message, "from_user", None), "id", 0) or 0)

	if len(command) > 1 and is_new_user and user_doc:
		try:
			referrer_id = int(command[1])
		except (TypeError, ValueError):
			referrer_id = 0

		if referrer_id and referrer_id != user_id:
			try:
				await save_referral_intent(referrer_id, user_id)
			except Exception:
				logger.exception("Failed to store referral intent referrer=%s referred=%s", referrer_id, user_id)

	if not user_doc:
		return

	from pyrogram.enums import ParseMode
	from pyrogram.types import ReplyKeyboardRemove
	from armada.utils.proofs import get_proof_channel_link

	# Check force sub status
	is_verified = await check_force_sub(client, user_id)

	# Fetch proofs channel link
	url, button_text = await get_proof_channel_link()

	main_text = (
		"⌈ ⚡ ғʀᴇᴇ ɪɴsᴛᴀ ʟɪᴋᴇs & ᴠɪᴇᴡs ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>👋 Welcome,</b>\n\n"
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

	if is_verified:
		await safe_reply_photo(message, photo_path, caption=main_text, reply_markup=markup)
		await message.reply(
			"<b>🎯 Choose an option below.</b>",
			parse_mode=ParseMode.HTML,
			reply_markup=get_persistent_keyboard(await is_emperor(user_id))
		)
		
		# Finalize referrals / welcome bonus
		await clear_force_sub_prompt(user_id)
		try:
			res = await finalize_pending_referral(user_id, client=client)
			if isinstance(res, dict) and res.get("welcome_claimed"):
				from armada.database.referrals import send_welcome_bonus_screen
				await send_welcome_bonus_screen(client, user_id)
		except Exception:
			logger.exception("Failed to finalize pending referral referred=%s", user_id)
	else:
		# Show start welcome message with the proofs inline button first
		await safe_reply_photo(message, photo_path, caption=main_text, reply_markup=markup)
		# Then prompt force sub
		await send_force_sub_prompt(client, message)





@bot.on_callback_query(filters.regex("^close$"))
async def close_callback(client, query):
	try:
		await query.message.delete()
	except Exception:
		pass
	try:
		await query.answer()
	except Exception:
		pass


@bot.on_callback_query(filters.regex(r"^cooldown:refresh$"))
async def cooldown_refresh_callback(client, query):
	user = getattr(query, "from_user", None)
	if not user:
		await query.answer()
		return
	from armada.utils.command_cooldown import (
		clear_cooldown_notice,
		format_cooldown_lifted_message,
		get_current_cooldown_remaining,
		refresh_cooldown_notice,
	)
	uid = int(user.id)
	remaining = await get_current_cooldown_remaining(uid)
	if remaining <= 0:
		await clear_cooldown_notice(uid)
		try:
			await query.message.edit_text(format_cooldown_lifted_message())
		except Exception:
			pass
		await query.answer("Cooldown lifted!")
	else:
		await refresh_cooldown_notice(client, query.message, uid)
		await query.answer("Cooldown updated.")
