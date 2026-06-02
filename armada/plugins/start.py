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
from armada.utils.force_sub import check_force_sub, clear_force_sub_prompt, send_force_sub_prompt
from armada.utils.keyboards import get_back_keyboard, get_dashboard_keyboard

_PROOFS_URL_ENV_KEYS = ("PROOFS_CHANNEL_URL", "WITHDRAWAL_PROOFS_URL", "PROOFS_URL")


def _dashboard_text(user_doc: dict | None) -> str:
	balance = int((user_doc or {}).get("balance", 0) or 0)
	referrals = int((user_doc or {}).get("total_referrals", (user_doc or {}).get("referrals", 0)) or 0)
	return (
		f"💰 Balance: {balance} Hearts\n"
		f"👥 Referrals: {referrals}\n\n"
		"━━━━━━━━━━━━━━━━\n\n"
		"Earn Hearts by inviting friends."
	)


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


async def _render_dashboard(client, message, user_doc: dict | None = None):
	if user_doc is None:
		user = getattr(message, "from_user", None)
		user_doc = await get_user(int(user.id)) if user else None

	await message.reply(_dashboard_text(user_doc), reply_markup=get_dashboard_keyboard())


async def _edit_dashboard(query, user_id: int):
	user_doc = await get_user(user_id)
	await query.message.edit_text(_dashboard_text(user_doc), reply_markup=get_dashboard_keyboard())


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
		await finalize_pending_referral(user_id, client=client)
	except Exception:
		logger.exception("Failed to finalize pending referral referred=%s", user_id)

	await _render_dashboard(client, message, await get_user(user_id))


@bot.on_callback_query(filters.regex(r"^(invite_friends|daily_bonus|withdraw|balance|proofs|back_dashboard)$"))
async def dashboard_callbacks(client, query):
	data = str(getattr(query, "data", "") or "")
	user = getattr(query, "from_user", None)
	if not user:
		return

	user_id = int(user.id)
	if not await enforce_access(client, query):
		return

	await query.answer()
	user_doc = await get_user(user_id)

	if data == "back_dashboard":
		await _edit_dashboard(query, user_id)
		return

	if data == "invite_friends":
		bot_username = await _get_bot_username(client)
		referral_link = f"https://t.me/{bot_username}?start={user_id}" if bot_username else ""
		referrals = int((user_doc or {}).get("total_referrals", (user_doc or {}).get("referrals", 0)) or 0)
		text = (
			"👥 Invite Friends\n\n"
			"Earn:\n"
			"10 Hearts Per Referral\n\n"
			"Your Referral Link:\n\n"
			f"{referral_link}\n\n"
			f"Current Referrals:\n{referrals}"
		)
		await query.message.edit_text(text, reply_markup=get_back_keyboard(), disable_web_page_preview=True)
		return

	if data == "balance":
		balance = int((user_doc or {}).get("balance", 0) or 0)
		referrals = int((user_doc or {}).get("total_referrals", (user_doc or {}).get("referrals", 0)) or 0)
		withdrawals = int((user_doc or {}).get("withdrawals", 0) or 0)
		first_withdrawal_done = bool((user_doc or {}).get("first_withdrawal_done", False))
		text = (
			"💰 Balance\n\n"
			f"Hearts: {balance}\n"
			f"Referrals: {referrals}\n"
			f"Withdrawals: {withdrawals}\n"
			f"First Withdrawal: {'Completed' if first_withdrawal_done else 'Not Completed'}"
		)
		await query.message.edit_text(text, reply_markup=get_back_keyboard())
		return

	if data == "daily_bonus":
		async with bonus_claim_guard(user_id):
			try:
				user_doc = await get_user(user_id)
				remaining_seconds = get_daily_bonus_remaining_seconds((user_doc or {}).get("last_bonus_claim"))
				if remaining_seconds > 0:
					await query.message.edit_text(build_bonus_cooldown_message(remaining_seconds), reply_markup=get_back_keyboard())
					return

				dice_message = await client.send_dice(chat_id=user_id, emoji="🎲")
				roll = int(getattr(getattr(dice_message, "dice", None), "value", 0) or 0)
				reward = get_bonus_reward(roll)
				if reward <= 0:
					await query.message.edit_text("⚠️ Daily Bonus could not be processed.", reply_markup=get_back_keyboard())
					return

				if roll == JACKPOT_ROLL:
					await send_bonus_jackpot_reaction(client, user_id, int(getattr(dice_message, "id", 0) or 0))

				claimed_user = await claim_daily_bonus(user_id, roll)
				if not claimed_user:
					latest_user = await get_user(user_id)
					remaining_seconds = get_daily_bonus_remaining_seconds((latest_user or {}).get("last_bonus_claim"))
					await query.message.edit_text(build_bonus_cooldown_message(remaining_seconds), reply_markup=get_back_keyboard())
					return

				balance = int((claimed_user or {}).get("balance", 0) or 0)
				text = build_bonus_result_message(roll, reward, balance)
				await query.message.edit_text(text, reply_markup=get_back_keyboard())
			except Exception:
				logger.exception("Daily bonus flow failed for user=%s", user_id)
				await query.message.edit_text("⚠️ Daily Bonus is temporarily unavailable.", reply_markup=get_back_keyboard())
		return

	if data == "withdraw":
		await query.message.edit_text("🚧 Coming Soon", reply_markup=get_back_keyboard())
		return

	if data == "proofs":
		proofs_url = _proofs_url()
		if not proofs_url:
			await query.message.edit_text("🚧 Proofs URL not configured.", reply_markup=get_back_keyboard())
			return

		await query.message.edit_text(
			"📢 Withdrawal Proofs\n\nOpen the configured proofs channel below.",
			reply_markup=InlineKeyboardMarkup(
				[
					[InlineKeyboardButton("📢 Open Proofs Channel", url=proofs_url)],
					[InlineKeyboardButton("🔙 Back", callback_data="back_dashboard")],
				]
			),
		)
		return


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
