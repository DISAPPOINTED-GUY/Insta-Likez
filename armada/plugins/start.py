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

_PROOFS_URL_ENV_KEYS = ("PROOFS_CHANNEL_URL", "WITHDRAWAL_PROOFS_URL", "PROOFS_URL")





async def _ensure_user(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return None, False

	user_id = int(user.id)
	existing_user = await get_user(user_id)
	if existing_user:
		await update_last_active(user_id)
		return existing_user, False

	await add_user(user_id)
	await update_last_active(user_id)
	return await get_user(user_id), True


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

	if not await check_force_sub(client, user_id):
		await send_force_sub_prompt(client, message)
		return

	await clear_force_sub_prompt(user_id)
	try:
		res = await finalize_pending_referral(user_id, client=client)
		if isinstance(res, dict) and res.get("welcome_claimed"):
			from armada.database.referrals import send_welcome_bonus_screen
			await send_welcome_bonus_screen(client, user_id)
	except Exception:
		logger.exception("Failed to finalize pending referral referred=%s", user_id)

	from pyrogram.enums import ParseMode
	text = (
		"⌈ ⚡ ɪɴsᴛᴀ-ʟɪᴋᴇᴢ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Welcome to Insta-Likez.\n\n"
		"Earn Likes and Views through referrals, daily rewards, and platform activity.\n\n"
		"Withdraw Likes and Views once you reach the required milestones.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"🎯 <b>Choose an option below to continue.</b>"
	)
	await message.reply(text, parse_mode=ParseMode.HTML, reply_markup=get_persistent_keyboard(await is_emperor(user_id)))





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
