import time
import logging
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from armada.__init__ import bot, PROOFS_CHANNEL_ID

# Caching fields (1 day = 86400 seconds)
_cached_link: str | None = None
_cached_time: float = 0.0

logger = logging.getLogger("armada.utils.proofs")

async def get_proof_channel_link() -> tuple[str, str]:
	"""Resolves the proof channel invite link/username and returns (url, button_text).

	Caches the link for 1 day to prevent creating excessive invite links.
	"""
	global _cached_link, _cached_time

	now = time.time()
	if _cached_link and (now - _cached_time < 86400):
		return _cached_link, "⌈ 📸 ᴠɪᴇᴡ ᴘʀᴏᴏғs ⌋"

	if not PROOFS_CHANNEL_ID:
		return "", "⌈ 📸 ᴠɪᴇᴡ ᴘʀᴏᴏғs ⌋"

	try:
		try:
			channel_id = int(PROOFS_CHANNEL_ID)
		except (ValueError, TypeError):
			channel_id = PROOFS_CHANNEL_ID

		chat = await bot.get_chat(channel_id)
		username = getattr(chat, "username", None)
		if username:
			url = f"https://t.me/{username}"
		else:
			# Private channel: create a chat invite link with join request required
			invite = await bot.create_chat_invite_link(
				channel_id,
				creates_join_request=True
			)
			url = getattr(invite, "invite_link", "")

		if url:
			_cached_link = url
			_cached_time = now
			return url, "⌈ 📸 ᴠɪᴇᴡ ᴘʀᴏᴏғs ⌋"
	except Exception as e:
		logger.warning(f"Failed to resolve proof channel link: {e}")

	# Fallback if resolving failed but cache exists
	if _cached_link:
		return _cached_link, "⌈ 📸 ᴠɪᴇᴡ ᴘʀᴏᴏғs ⌋"

	return "", "⌈ 📸 ᴠɪᴇᴡ ᴘʀᴏᴏғs ⌋"
