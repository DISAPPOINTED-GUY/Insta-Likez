from datetime import datetime, timedelta, timezone

from armada.__init__ import InlineKeyboardButton, InlineKeyboardMarkup, async_user_state_collection, bot, logger
from armada.database.forcesub_channels import (
	get_force_sub_channels as _get_registry_channels,
	get_pending_request_channel_ids,
	remove_pending_requests,
)
from armada.database.users import is_force_sub_verified, mark_force_sub_verified
from armada.utils.message_safe import safe_send_message
from pymongo.errors import DuplicateKeyError
from pyrogram.errors import MessageNotModified, UserNotParticipant


_FORCE_SUB_PROMPT_WINDOW_SECONDS = 45
_FORCE_SUB_PROMPT_INDEX_READY = False

_PENDING_RESUME_COMMANDS = set()


async def _ensure_prompt_index() -> None:
	global _FORCE_SUB_PROMPT_INDEX_READY
	if _FORCE_SUB_PROMPT_INDEX_READY:
		return

	await async_user_state_collection.create_index("user_id", unique=True)
	_FORCE_SUB_PROMPT_INDEX_READY = True


async def _resolve_channel_ids(channels: list | None = None) -> list[int]:
	if channels is not None:
		return [int(channel) for channel in channels if str(channel).strip()]
	registry = await _get_registry_channels()
	return [int(doc.get("channel_id")) for doc in registry if int(doc.get("channel_id", 0) or 0)]


async def get_unjoined_channels(client, user_id: int, channels: list | None = None) -> list:
	"""Return list of channel IDs from provided channels (or registry) that the user has NOT joined."""
	channel_ids = await _resolve_channel_ids(channels)
	if not channel_ids:
		return []

	valid_statuses = {"member", "administrator", "owner", "creator"}

	async def _collect_unjoined(target_client) -> list[int]:
		unjoined = []
		for channel in channel_ids:
			try:
				member = await target_client.get_chat_member(channel, int(user_id))
				if member.status.value not in valid_statuses:
					unjoined.append(channel)
			except UserNotParticipant:
				unjoined.append(channel)
			except Exception as exc:
				logger.warning(f"Force-sub check failed for channel {channel}: {exc}")
				unjoined.append(channel)
		return unjoined

	return await _collect_unjoined(client)


async def check_force_sub(client, user_id: int, channels: list | None = None) -> bool:
	"""Return whether a previously verified user still satisfies live membership."""
	channel_ids = await _resolve_channel_ids(channels)
	if not channel_ids:
		return True
	if not await is_force_sub_verified(int(user_id)):
		return False
	return not await get_unjoined_channels(client, int(user_id), channel_ids)


async def force_sub_check(user_id: int) -> bool:
	"""Return whether a verified user currently belongs to every required channel."""
	return await check_force_sub(bot, int(user_id))


async def verify_force_sub_channels(client, user_id: int, channels: list | None = None) -> tuple[bool, str, int]:
	channel_ids = await _resolve_channel_ids(channels)
	if not channel_ids:
		await mark_force_sub_verified(int(user_id))
		return True, "NO_CHANNELS", 0

	if await is_force_sub_verified(int(user_id)):
		unjoined = await get_unjoined_channels(client, int(user_id), channel_ids)
		if unjoined:
			return False, "NOT_MEMBER", int(unjoined[0])
		return True, "ALREADY_VERIFIED", 0

	# Historical evidence is required only for the first transition into verified state.
	evidence_channel_ids = await get_pending_request_channel_ids(int(user_id), channel_ids)
	for channel_id in channel_ids:
		if int(channel_id) not in evidence_channel_ids:
			return False, "MISSING_EVIDENCE", int(channel_id)

		try:
			member = await client.get_chat_member(channel_id, int(user_id))
			if member.status.value in {"member", "administrator", "owner", "creator"}:
				continue
		except UserNotParticipant:
			pass
		except Exception as exc:
			logger.warning("Force-sub member check failed for channel %s: %s", channel_id, exc)

		return False, "NOT_MEMBER", int(channel_id)

	await mark_force_sub_verified(int(user_id))
	await remove_pending_requests(int(user_id), channel_ids)
	return True, "VERIFIED", 0


async def get_invite_links(client, channels: list = None) -> list:
	"""Return list of (title, url) tuples for the given channels.

	If *channels* is not provided, enabled registry channels are used.
	"""
	if channels is None:
		channels = await _resolve_channel_ids(None)
	registry = {
		int(doc.get("channel_id")): doc
		for doc in await _get_registry_channels()
	}
	links = []
	for channel in channels:
		channel_id = int(channel)
		channel_doc = registry.get(channel_id, {})
		title = str(channel_doc.get("title") or channel_doc.get("channel_title") or "Channel")
		url = str(channel_doc.get("invite_url") or channel_doc.get("channel_link") or "").strip()
		username = str(channel_doc.get("username") or channel_doc.get("channel_username") or "").strip().lstrip("@")
		if not url and username:
			url = f"https://t.me/{username}"
		try:
			chat = await client.get_chat(channel_id)
			title = getattr(chat, "title", None) or title
			url = url or getattr(chat, "invite_link", None)
			if not url:
				invite = await client.create_chat_invite_link(channel_id)
				url = getattr(invite, "invite_link", None)
			if url:
				links.append((title, url))
		except Exception as exc:
			logger.warning("Could not fetch invite link for channel %s: %s", channel_id, exc)
			if url:
				links.append((title, url))

	return links


async def _should_send_force_sub_prompt(user_id: int, window_seconds: int = _FORCE_SUB_PROMPT_WINDOW_SECONDS) -> bool:
	await _ensure_prompt_index()
	now = datetime.now(timezone.utc)
	cutoff = now - timedelta(seconds=max(1, int(window_seconds)))
	try:
		result = await async_user_state_collection.update_one(
			{
				"user_id": int(user_id),
				"$or": [
					{"force_sub_prompt_at": {"$lte": cutoff}},
					{"force_sub_prompt_at": {"$exists": False}},
				],
			},
			{
				"$set": {
					"force_sub_prompt_at": now,
				},
				"$setOnInsert": {
					"user_id": int(user_id),
				},
			},
			upsert=True,
		)
		return bool(result.upserted_id is not None or result.modified_count)
	except DuplicateKeyError:
		# Document already exists and the prompt window has not elapsed yet.
		return False


async def clear_force_sub_prompt(user_id: int) -> None:
	await _ensure_prompt_index()
	await async_user_state_collection.update_one(
		{"user_id": int(user_id)},
		{
			"$unset": {
				"force_sub_prompt_at": "",
				"force_sub_prompt_message_id": "",
				"force_sub_prompt_chat_id": "",
				"force_sub_prompt_text": "",
			}
		},
		upsert=False,
	)


async def store_pending_force_sub_command(user_id: int, command: str, text: str, chat_id: int | None = None, message_id: int | None = None) -> None:
	await _ensure_prompt_index()
	command_name = str(command or "").lstrip("/").split(maxsplit=1)[0].lower()
	if command_name not in _PENDING_RESUME_COMMANDS:
		return
	await async_user_state_collection.update_one(
		{"user_id": int(user_id)},
		{
			"$set": {
				"force_sub_pending_command": command_name,
				"force_sub_pending_text": str(text or ""),
			},
			"$setOnInsert": {"user_id": int(user_id)},
		},
		upsert=True,
	)
	if chat_id is not None:
		await async_user_state_collection.update_one(
			{"user_id": int(user_id)},
			{"$set": {"force_sub_pending_chat_id": int(chat_id)}},
			upsert=False,
		)
	if message_id is not None:
		await async_user_state_collection.update_one(
			{"user_id": int(user_id)},
			{"$set": {"force_sub_pending_message_id": int(message_id)}},
			upsert=False,
		)


async def get_pending_force_sub_command(user_id: int) -> dict:
	await _ensure_prompt_index()
	doc = await async_user_state_collection.find_one(
		{"user_id": int(user_id)},
		{
			"_id": 0,
			"force_sub_pending_command": 1,
			"force_sub_pending_text": 1,
			"force_sub_pending_chat_id": 1,
			"force_sub_pending_message_id": 1,
		},
	)
	return doc or {}


async def clear_pending_force_sub_command(user_id: int) -> None:
	await _ensure_prompt_index()
	await async_user_state_collection.update_one(
		{"user_id": int(user_id)},
		{
			"$unset": {
				"force_sub_pending_command": "",
				"force_sub_pending_text": "",
				"force_sub_pending_chat_id": "",
				"force_sub_pending_message_id": "",
			}
		},
		upsert=False,
	)


async def _get_last_prompt_state(user_id: int) -> dict:
	await _ensure_prompt_index()
	doc = await async_user_state_collection.find_one(
		{"user_id": int(user_id)},
		{
			"_id": 0,
			"force_sub_prompt_message_id": 1,
			"force_sub_prompt_chat_id": 1,
			"force_sub_prompt_text": 1,
			"force_sub_prompt_channels": 1,
		},
	)
	return doc or {}


async def _store_prompt_state(user_id: int, chat_id: int, message_id: int, text: str, channels: list | None = None) -> None:
	await _ensure_prompt_index()
	channel_ids = await _resolve_channel_ids(channels)
	await async_user_state_collection.update_one(
		{"user_id": int(user_id)},
		{
			"$set": {
				"force_sub_prompt_chat_id": int(chat_id),
				"force_sub_prompt_message_id": int(message_id),
				"force_sub_prompt_text": str(text),
				"force_sub_prompt_channels": channel_ids,
			}
		},
		upsert=True,
	)


async def _edit_existing_prompt_if_possible(client, user_id: int, text: str, markup) -> bool:
	state = await _get_last_prompt_state(user_id)
	chat_id = state.get("force_sub_prompt_chat_id")
	message_id = state.get("force_sub_prompt_message_id")
	last_text = state.get("force_sub_prompt_text")
	if chat_id is None or message_id is None:
		return False

	if str(last_text or "") == str(text):
		return True

	try:
		await client.edit_message_text(int(chat_id), int(message_id), text, reply_markup=markup)
		await _store_prompt_state(user_id, int(chat_id), int(message_id), text, channels=state.get("force_sub_prompt_channels"))
		return True
	except MessageNotModified:
		return True
	except Exception:
		return False


async def _get_owner_pause_state(owner_id: int) -> dict:
	"""Return the stored pause-notification state for the owner.

	Fields returned: force_sub_notified (bool), last_pending_count (int).
	"""
	await _ensure_prompt_index()
	doc = await async_user_state_collection.find_one(
		{"user_id": int(owner_id)},
		{"_id": 0, "force_sub_notified": 1, "last_pending_count": 1},
	)
	return doc or {}


async def _set_owner_pause_state(owner_id: int, notified: bool, last_pending_count: int | None = None) -> None:
	"""Persist force_sub_notified (and optionally last_pending_count) for the owner."""
	await _ensure_prompt_index()
	update_fields: dict = {"force_sub_notified": bool(notified)}
	if last_pending_count is not None:
		update_fields["last_pending_count"] = int(last_pending_count)
	await async_user_state_collection.update_one(
		{"user_id": int(owner_id)},
		{
			"$set": update_fields,
			"$setOnInsert": {"user_id": int(owner_id)},
		},
		upsert=True,
	)


async def send_force_sub_prompt(client, update, channels: list | None = None, text: str | None = None) -> bool:
	try:
		user = getattr(update, "from_user", None)
		if not user:
			return False

		user_id = int(user.id)
		should_send = await _should_send_force_sub_prompt(user_id)

		registry = await _get_registry_channels()
		channels = await _resolve_channel_ids(channels)
		unjoined = await get_unjoined_channels(client, user_id, channels=channels)
		verified_before = await is_force_sub_verified(user_id)
		prompt_channels = unjoined if verified_before else channels
		links = await get_invite_links(client, prompt_channels)
		count = len(prompt_channels)
		channel_names = {
			int(doc.get("channel_id")): str(doc.get("title") or doc.get("channel_title") or "Required Channel")
			for doc in registry
		}
		missing_lines = "\n".join(
			f"- {channel_names.get(int(channel_id), 'Required Channel')}"
			for channel_id in prompt_channels
		)
		if text is None:
			text = (
				"Access restricted.\n\n"
				"Join all required channels and press Verify.\n\n"
				f"{missing_lines}\n\n"
				f"Missing channels: {count}"
			)
		buttons = [
			[InlineKeyboardButton(f"📢 Join {title}", url=url)]
			for title, url in links
		]
		buttons.append([InlineKeyboardButton("⌈ ✅ ɪ'ᴠᴇ ᴊᴏɪɴᴇᴅ — ᴠᴇʀɪғʏ ⌋", callback_data="verify_force_sub")])
		markup = InlineKeyboardMarkup(buttons)
		text = str(text or (
			"⌈ 🔒 ᴀᴄᴄᴇss ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
			f"Join **{count}** required channel{'s' if count != 1 else ''} to restore access.\n\n"
			"Join the channels below, then tap Verify."
		))

		if not should_send:
			edited = await _edit_existing_prompt_if_possible(client, user_id, text, markup)
			if edited:
				return True

		message = getattr(update, "message", None)
		if message is not None:
			try:
				sent = await message.edit_text(text, reply_markup=markup)
				target_message = sent or message
				chat = getattr(target_message, "chat", None)
				chat_id = getattr(chat, "id", None)
				message_id = getattr(target_message, "id", None)
				if chat_id is not None and message_id is not None:
					await _store_prompt_state(user_id, int(chat_id), int(message_id), text, channels=channels)
			except MessageNotModified:
				target_message = message
				chat = getattr(target_message, "chat", None)
				chat_id = getattr(chat, "id", None)
				message_id = getattr(target_message, "id", None)
				if chat_id is not None and message_id is not None:
					await _store_prompt_state(user_id, int(chat_id), int(message_id), text, channels=channels)
			return True

		if hasattr(update, "reply"):
			sent = await update.reply(text, reply_markup=markup)
			chat = getattr(sent, "chat", None)
			chat_id = getattr(chat, "id", None)
			message_id = getattr(sent, "id", None)
			if chat_id is not None and message_id is not None:
				await _store_prompt_state(user_id, int(chat_id), int(message_id), text, channels=channels)
			return True

		sent = await safe_send_message(client, user_id, text, reply_markup=markup)
		chat = getattr(sent, "chat", None)
		chat_id = getattr(chat, "id", None)
		message_id = getattr(sent, "id", None)
		if chat_id is not None and message_id is not None:
			await _store_prompt_state(user_id, int(chat_id), int(message_id), text, channels=channels)

		return True
	except Exception as exc:
		logger.warning("Force-sub prompt failed for %s: %s", getattr(getattr(update, 'from_user', None), 'id', 'unknown'), exc)
		try:
			user = getattr(update, "from_user", None)
			if user:
				await clear_force_sub_prompt(int(user.id))
		except Exception:
			pass
		return False
