from datetime import datetime, timedelta, timezone

from armada.__init__ import InlineKeyboardButton, InlineKeyboardMarkup, async_user_state_collection, bot, logger
from armada.database.forcesub_channels import (
	get_force_sub_channels as _get_registry_channels,
	get_pending_request_channel_ids,
	remove_pending_requests,
	get_cached_invite_link,
	set_cached_invite_link,
	remove_pending_request,
	has_pending_request,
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
	unjoined = []
	for channel in channel_ids:
		channel_id = int(channel)
		is_member = False
		try:
			member = await client.get_chat_member(channel_id, int(user_id))
			if member.status.value in valid_statuses:
				is_member = True
		except UserNotParticipant:
			pass
		except Exception as exc:
			logger.warning(f"Force-sub check failed for channel {channel_id}: {exc}")

		if is_member:
			# Live check succeeded. Delete join-request evidence as they are active member.
			await remove_pending_request(int(user_id), channel_id)
			continue

		# Secondary check: Join Request Evidence
		has_evidence = await has_pending_request(int(user_id), channel_id)
		if has_evidence:
			# Evidence found: request is pending, they satisfy verification for now.
			continue

		# Fail: neither check succeeded.
		unjoined.append(channel_id)

	return unjoined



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

	registry = {
		int(doc.get("channel_id")): doc
		for doc in await _get_registry_channels()
	}

	async def _determine_reason(fail_chan_id: int) -> str:
		channel_doc = registry.get(fail_chan_id, {})
		username = channel_doc.get("username") or channel_doc.get("channel_username")
		if not username:
			try:
				chat = await client.get_chat(fail_chan_id)
				username = getattr(chat, "username", None)
			except Exception:
				pass
		return "NOT_MEMBER" if username else "MISSING_EVIDENCE"

	if await is_force_sub_verified(int(user_id)):
		unjoined = await get_unjoined_channels(client, int(user_id), channel_ids)
		if unjoined:
			fail_chan = int(unjoined[0])
			reason = await _determine_reason(fail_chan)
			return False, reason, fail_chan
		return True, "ALREADY_VERIFIED", 0

	valid_statuses = {"member", "administrator", "owner", "creator"}

	for channel_id in channel_ids:
		channel_id = int(channel_id)
		
		# Step 1: Live Membership Check
		is_member = False
		try:
			member = await client.get_chat_member(channel_id, int(user_id))
			if member.status.value in valid_statuses:
				is_member = True
		except UserNotParticipant:
			pass
		except Exception as exc:
			logger.warning("Force-sub member check failed for channel %s: %s", channel_id, exc)

		if is_member:
			# Live check succeeded. Delete join-request evidence as they are active member.
			await remove_pending_request(int(user_id), channel_id)
			continue

		# Step 2: Join Request Evidence Check
		has_evidence = await has_pending_request(int(user_id), channel_id)
		if has_evidence:
			# Evidence found: request is pending, they satisfy verification for now.
			continue

		# Step 3: Neither succeeded -> Verification fails.
		reason = await _determine_reason(channel_id)
		return False, reason, channel_id

	# All channels passed verification (either active member or pending request evidence).
	await mark_force_sub_verified(int(user_id))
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
		
		# Initialize username and url from DB fallback
		username = str(channel_doc.get("username") or channel_doc.get("channel_username") or "").strip().lstrip("@")
		url = ""
		
		try:
			chat = await client.get_chat(channel_id)
			title = getattr(chat, "title", None) or title
			username = getattr(chat, "username", None) or username
		except Exception as exc:
			logger.warning("Could not fetch chat metadata for channel %s: %s", channel_id, exc)

		if username:
			url = f"https://t.me/{username}"
		else:
			# Private channel: check cache first
			cached_url = await get_cached_invite_link(channel_id)
			if cached_url:
				url = cached_url
			else:
				# Generate new invite link with join request
				try:
					invite = await client.create_chat_invite_link(channel_id, creates_join_request=True)
					url = getattr(invite, "invite_link", None)
				except TypeError:
					# Fallback if creates_join_request parameter is not supported by Pyrogram version
					try:
						invite = await client.create_chat_invite_link(channel_id)
						url = getattr(invite, "invite_link", None)
					except Exception as inner_exc:
						logger.warning("Could not generate standard invite link for channel %s: %s", channel_id, inner_exc)
				except Exception as exc:
					logger.warning("Could not generate invite link with creates_join_request for channel %s: %s", channel_id, exc)

				if url:
					await set_cached_invite_link(channel_id, url)
				else:
					# Fallback to whatever URL is in the DB
					url = str(channel_doc.get("invite_url") or channel_doc.get("channel_link") or "").strip()

		title_clean = str(title).strip()
		if not title_clean or title_clean.lower().startswith("env"):
			title_clean = "Channel"

		if url:
			links.append((title_clean, url))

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

		# Build channel list from live-fetched titles (not raw DB names or env placeholders)
		real_titles = []
		if links:
			for title, url in links:
				title_clean = str(title).strip()
				if title_clean and not title_clean.lower().startswith("env") and title_clean.lower() != "channel":
					real_titles.append(f"📢 {title_clean}")
		else:
			channel_names = {
				int(doc.get("channel_id")): str(doc.get("title") or doc.get("channel_title") or "").strip()
				for doc in registry
			}
			for channel_id in prompt_channels:
				title = channel_names.get(int(channel_id), "")
				if title and not title.lower().startswith("env") and title.lower() != "channel":
					real_titles.append(f"📢 {title}")

		missing_lines = "\n".join(real_titles)

		if text is None:
			text_parts = [
    "⌈ 📲 ᴊᴏɪɴ ʀᴇǫᴜɪʀᴇᴅ ⌋\n\n",
    "<b>🎁 Your Rewards Are Waiting</b>\n",
    "Join the channels below and tap <b>✅ Verify</b> to unlock Free Likes and Views"
]
			if missing_lines:
				text_parts.append(f"\n\n{missing_lines}")
			text_parts.append(
				"\n\n━━━━━━━━━━━━━━\n\n"
				"<i>Tap the button to join, then press Verify.</i>"
			)
			text = "".join(text_parts)
		buttons = [
			[InlineKeyboardButton(f"📢 Join {title}", url=url)]
			for title, url in links
		]
		buttons.append([InlineKeyboardButton("⌈ ✅ ɪ'ᴠᴇ ᴊᴏɪɴᴇᴅ — ᴠᴇʀɪғʏ ⌋", callback_data="verify_force_sub")])
		markup = InlineKeyboardMarkup(buttons)

		if not should_send:
			edited = await _edit_existing_prompt_if_possible(client, user_id, text, markup)
			if edited:
				return True

		# Always reply (never edit) so the start message above is preserved
		if hasattr(update, "reply"):
			sent = await update.reply(text, reply_markup=markup)
			chat = getattr(sent, "chat", None)
			chat_id = getattr(chat, "id", None)
			message_id = getattr(sent, "id", None)
			if chat_id is not None and message_id is not None:
				await _store_prompt_state(user_id, int(chat_id), int(message_id), text, channels=channels)
			return True

		message = getattr(update, "message", None)
		if message is not None and hasattr(message, "reply"):
			sent = await message.reply(text, reply_markup=markup)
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
