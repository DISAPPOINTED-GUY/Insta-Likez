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
from armada.plugins.start import _render_dashboard, _get_bot_username


@bot.on_message(filters.private & filters.regex("^📊 Dashboard$"))
async def nav_dashboard(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return
	await _render_dashboard(client, message)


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
	
	text = (
		"👥 Invite Friends\n\n"
		"Earn:\n"
		"10 Hearts Per Referral\n\n"
		"Your Referral Link:\n\n"
		f"{referral_link}\n\n"
		f"Current Referrals:\n{referrals}"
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
			reward = get_bonus_reward(roll)
			if reward <= 0:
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

			balance = int((claimed_user or {}).get("balance", 0) or 0)
			text = build_bonus_result_message(roll, reward, balance)
			await message.reply(text)
		except Exception:
			logger.exception("Daily bonus flow failed for user=%s", user_id)
			await message.reply("⚠️ Daily Bonus is temporarily unavailable.")


@bot.on_message(filters.private & filters.regex("^ℹ️ Help$"))
async def nav_help(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	if not await enforce_access(client, message):
		return

	help_text = (
		"ℹ️ **Help & Information**\n\n"
		"Welcome to Insta-Likez! Here you can earn Hearts by inviting friends and claiming your daily bonus.\n\n"
		"Use the buttons on your keyboard to navigate.\n"
		"- **Dashboard**: View your balance and withdraw.\n"
		"- **Referrals**: Get your referral link.\n"
		"- **Daily Bonus**: Claim free Hearts every 24 hours.\n"
	)
	await message.reply(help_text)
