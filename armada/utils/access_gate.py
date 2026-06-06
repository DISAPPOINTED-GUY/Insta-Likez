from armada.__init__ import logger, users_collection
from armada.database.referrals import finalize_pending_referral
from armada.database.users import add_user
from armada.utils.force_sub import check_force_sub, clear_force_sub_prompt, send_force_sub_prompt, store_pending_force_sub_command
from armada.utils.command_cooldown import check_command_cooldown, clear_cooldown_notice, format_cooldown_lifted_message, publish_cooldown_notice


def _extract_user_id(update) -> int | None:
	user = getattr(update, "from_user", None)
	if not user:
		return None

	try:
		return int(user.id)
	except (TypeError, ValueError):
		return None


async def enforce_access(client, update) -> bool:
	try:
		user_id = _extract_user_id(update)
		if user_id is None:
			return False

		# Apply cooldown only to command messages; keep callbacks/UI flows unthrottled.
		command = ""
		data = ""
		try:
			command_list = getattr(update, "command", None) or []
			if command_list:
				command = str(command_list[0]).lower()
		except Exception:
			command = ""
		try:
			data = str(getattr(update, "data", "") or "")
		except Exception:
			data = ""

		if command:
			try:
				allowed, remaining, lifted = await check_command_cooldown(int(user_id), command=command, data=data)
			except Exception:
				logger.exception("command cooldown check failed — failing open")
				allowed, remaining, lifted = True, 0, False

			if not allowed:
				try:
					await publish_cooldown_notice(client, update, int(user_id), remaining_seconds=int(remaining))
				except Exception:
					logger.exception("failed to notify user about cooldown")
				return False

			if lifted:
				try:
					await clear_cooldown_notice(int(user_id))
					await client.send_message(int(user_id), format_cooldown_lifted_message())
				except Exception:
					pass

		user_doc = await users_collection.find_one({"user_id": int(user_id)}, {"_id": 1})
		user_exists = bool(user_doc)
		if not user_exists:
			user = getattr(update, "from_user", None)
			await add_user(
				user_id,
				first_name=getattr(user, "first_name", None) if user else None,
				last_name=getattr(user, "last_name", None) if user else None,
				username=getattr(user, "username", None) if user else None
			)

		if await check_force_sub(client, user_id):
			await clear_force_sub_prompt(user_id)
			try:
				res = await finalize_pending_referral(user_id, client=client)
				if isinstance(res, dict) and res.get("welcome_claimed"):
					from armada.database.referrals import send_welcome_bonus_screen
					await send_welcome_bonus_screen(client, user_id)
			except Exception:
				logger.exception("failed to finalize pending referral for %s", user_id)
			return True

		if command:
			try:
				message = getattr(update, "message", None)
				chat = getattr(message, "chat", None) if message else None
				await store_pending_force_sub_command(
					int(user_id),
					command,
					str(getattr(update, "text", "") or ""),
					chat_id=getattr(chat, "id", None),
					message_id=getattr(message, "id", None),
				)
			except Exception:
				logger.warning("failed to store pending force-sub command for %s", user_id, exc_info=True)

		if data and hasattr(update, "answer"):
			try:
				await update.answer("Join all required channels first.", show_alert=True)
			except Exception:
				pass
		await send_force_sub_prompt(client, update)
		return False
	except Exception as exc:
		logger.warning("enforce_access failed: %s", exc)
		return False
