import os
import logging
import asyncio
from pyrogram.errors import FloodWait
from pyrogram.enums import ParseMode, ChatAction

logger = logging.getLogger(__name__)


async def _send_action_safe(client, chat_id: int | str, action: ChatAction):
	try:
		if client and chat_id:
			await client.send_chat_action(chat_id, action)
	except Exception:
		pass


async def safe_send_message(client, chat_id: int | str, text: str, **kwargs):
	"""Sends a message safely with error handling and retry logic for FloodWait."""
	await _send_action_safe(client, chat_id, ChatAction.TYPING)
	try:
		return await client.send_message(chat_id, text, **kwargs)
	except FloodWait as e:
		wait_time = int(getattr(e, "value", 1) or 1)
		logger.warning(f"FloodWait encountered: sleeping for {wait_time}s")
		await asyncio.sleep(wait_time)
		return await client.send_message(chat_id, text, **kwargs)
	except Exception as e:
		logger.error(f"Failed to send message to {chat_id}: {e}", exc_info=True)
		return None


def is_valid_photo(photo) -> bool:
	"""Validates photo inputs for Pyrogram.
	Supports local paths, URLs, Telegram file IDs, raw bytes, and file-like objects.
	"""
	if not photo:
		return False

	# If it's bytes or bytearray, it's valid raw photo data
	if isinstance(photo, (bytes, bytearray)):
		return True

	# If it's a file-like object (e.g. io.BytesIO, or open file)
	if hasattr(photo, "read") and callable(getattr(photo, "read", None)):
		return True

	# If it's a string, it can be a path, a URL, or a file ID
	if isinstance(photo, str):
		# 1. URL check
		if photo.startswith(("http://", "https://")):
			return True

		# 2. Local path check (if it has separators or image extension)
		is_path_like = "/" in photo or "\\" in photo or photo.lower().endswith(
			(".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
		)
		if is_path_like:
			return os.path.exists(photo)

		# 3. Telegram file ID check (alphanumeric string with no spaces or slashes)
		if " " not in photo and "/" not in photo and "\\" not in photo:
			return True

	return False


_FILE_ID_CACHE: dict[tuple[str, int], str] = {}


def _get_cache_key(photo) -> tuple[str, int] | None:
	if not isinstance(photo, str) or not os.path.exists(photo):
		return None
	try:
		return (os.path.abspath(photo), os.stat(photo).st_mtime_ns)
	except OSError:
		return None


def _store_cached_file_id(cache_key: tuple[str, int] | None, sent_message) -> None:
	if not cache_key or sent_message is None:
		return
	photo_obj = getattr(sent_message, "photo", None)
	file_id = getattr(photo_obj, "file_id", None)
	if isinstance(file_id, str) and file_id:
		_FILE_ID_CACHE[cache_key] = file_id


async def safe_send_photo(client, chat_id: int | str, photo, caption: str = "", reply_markup=None, parse_mode=ParseMode.HTML, **kwargs):
	"""Sends a photo safely using client.send_photo with local-path file_id caching.
	If photo is invalid or fails, falls back to safe_send_message with the caption.
	"""
	if not is_valid_photo(photo):
		logger.warning(f"Photo input is invalid or missing: {photo}. Falling back to safe_send_message.")
		return await safe_send_message(client, chat_id, text=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)

	await _send_action_safe(client, chat_id, ChatAction.UPLOAD_PHOTO)

	cache_key = _get_cache_key(photo)
	cached_id = _FILE_ID_CACHE.get(cache_key) if cache_key else None
	if cached_id:
		try:
			return await client.send_photo(chat_id, cached_id, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		except FloodWait as e:
			wait_time = int(getattr(e, "value", 1) or 1)
			logger.warning(f"FloodWait encountered during safe_send_photo (cached): sleeping for {wait_time}s")
			await asyncio.sleep(wait_time)
			return await client.send_photo(chat_id, cached_id, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		except Exception:
			_FILE_ID_CACHE.pop(cache_key, None)

	if isinstance(photo, str) and os.path.exists(photo):
		try:
			with open(photo, "rb") as f:
				sent = await client.send_photo(chat_id, f, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
			_store_cached_file_id(cache_key, sent)
			return sent
		except FloodWait as e:
			wait_time = int(getattr(e, "value", 1) or 1)
			logger.warning(f"FloodWait encountered during safe_send_photo: sleeping for {wait_time}s")
			await asyncio.sleep(wait_time)
			with open(photo, "rb") as f:
				sent = await client.send_photo(chat_id, f, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
			_store_cached_file_id(cache_key, sent)
			return sent
		except Exception as e:
			logger.warning(f"Failed to send photo with opened file: {e}. Trying raw photo and fallback.", exc_info=True)

	try:
		sent = await client.send_photo(chat_id, photo, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		_store_cached_file_id(cache_key, sent)
		return sent
	except FloodWait as e:
		wait_time = int(getattr(e, "value", 1) or 1)
		logger.warning(f"FloodWait encountered during safe_send_photo: sleeping for {wait_time}s")
		await asyncio.sleep(wait_time)
		sent = await client.send_photo(chat_id, photo, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		_store_cached_file_id(cache_key, sent)
		return sent
	except Exception as e:
		logger.warning(f"Failed to send photo raw: {e}. Trying text fallback.", exc_info=True)
		return await safe_send_message(client, chat_id, text=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)


async def safe_reply_photo(message, photo, caption: str = "", reply_markup=None, parse_mode=ParseMode.HTML, **kwargs):
	"""Sends a photo reply safely with local-path file_id caching. Fallback to normal reply if invalid/missing."""
	client = getattr(message, "_client", None)

	if not is_valid_photo(photo):
		logger.warning(f"Photo input is invalid: {photo}. Falling back to safe text reply.")
		if client:
			await _send_action_safe(client, message.chat.id, ChatAction.TYPING)
		try:
			return await message.reply(caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		except Exception as e:
			logger.error(f"Failed to send text fallback reply: {e}", exc_info=True)
			return None

	if client:
		await _send_action_safe(client, message.chat.id, ChatAction.UPLOAD_PHOTO)

	cache_key = _get_cache_key(photo)
	cached_id = _FILE_ID_CACHE.get(cache_key) if cache_key else None
	if cached_id:
		try:
			return await message.reply_photo(cached_id, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		except FloodWait as e:
			wait_time = int(getattr(e, "value", 1) or 1)
			logger.warning(f"FloodWait encountered during reply_photo (cached): sleeping for {wait_time}s")
			await asyncio.sleep(wait_time)
			return await message.reply_photo(cached_id, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		except Exception:
			_FILE_ID_CACHE.pop(cache_key, None)

	if isinstance(photo, str) and os.path.exists(photo):
		try:
			with open(photo, "rb") as f:
				sent = await message.reply_photo(f, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
			_store_cached_file_id(cache_key, sent)
			return sent
		except FloodWait as e:
			wait_time = int(getattr(e, "value", 1) or 1)
			logger.warning(f"FloodWait encountered during reply_photo: sleeping for {wait_time}s")
			await asyncio.sleep(wait_time)
			with open(photo, "rb") as f:
				sent = await message.reply_photo(f, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
			_store_cached_file_id(cache_key, sent)
			return sent
		except Exception as e:
			logger.warning(f"Failed to reply photo with opened file: {e}. Trying raw photo and fallback.", exc_info=True)

	try:
		sent = await message.reply_photo(photo, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		_store_cached_file_id(cache_key, sent)
		return sent
	except FloodWait as e:
		wait_time = int(getattr(e, "value", 1) or 1)
		logger.warning(f"FloodWait encountered during reply_photo: sleeping for {wait_time}s")
		await asyncio.sleep(wait_time)
		sent = await message.reply_photo(photo, caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		_store_cached_file_id(cache_key, sent)
		return sent
	except Exception as e:
		logger.warning(f"Failed to reply photo raw: {e}. Trying text fallback.", exc_info=True)
		if client:
			await _send_action_safe(client, message.chat.id, ChatAction.TYPING)
		try:
			return await message.reply(caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		except Exception as e2:
			logger.error(f"Text fallback reply also failed: {e2}", exc_info=True)
			return None


async def safe_edit_message_media(message, photo, caption: str = "", reply_markup=None, parse_mode=ParseMode.HTML, **kwargs):
	"""Edits message media safely with local-path file_id caching. If it fails, falls back to edit_caption or edit_text."""
	from pyrogram.types import InputMediaPhoto

	if not is_valid_photo(photo):
		logger.warning(f"Photo input is invalid for edit_media: {photo}. Falling back to edit_caption.")
		try:
			return await message.edit_caption(caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		except Exception:
			try:
				return await message.edit_text(text=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
			except Exception as e:
				logger.error(f"Failed both edit_caption and edit_text fallbacks: {e}", exc_info=True)
				return None

	cache_key = _get_cache_key(photo)
	cached_id = _FILE_ID_CACHE.get(cache_key) if cache_key else None
	if cached_id:
		try:
			return await message.edit_media(
				media=InputMediaPhoto(cached_id, caption=caption, parse_mode=parse_mode),
				reply_markup=reply_markup,
				**kwargs
			)
		except FloodWait as e:
			wait_time = int(getattr(e, "value", 1) or 1)
			logger.warning(f"FloodWait encountered during edit_media (cached): sleeping for {wait_time}s")
			await asyncio.sleep(wait_time)
			return await message.edit_media(
				media=InputMediaPhoto(cached_id, caption=caption, parse_mode=parse_mode),
				reply_markup=reply_markup,
				**kwargs
			)
		except Exception:
			_FILE_ID_CACHE.pop(cache_key, None)

	if isinstance(photo, str) and os.path.exists(photo):
		try:
			with open(photo, "rb") as f:
				sent = await message.edit_media(
					media=InputMediaPhoto(f, caption=caption, parse_mode=parse_mode),
					reply_markup=reply_markup,
					**kwargs
				)
			_store_cached_file_id(cache_key, sent)
			return sent
		except FloodWait as e:
			wait_time = int(getattr(e, "value", 1) or 1)
			logger.warning(f"FloodWait encountered during edit_media: sleeping for {wait_time}s")
			await asyncio.sleep(wait_time)
			with open(photo, "rb") as f:
				sent = await message.edit_media(
					media=InputMediaPhoto(f, caption=caption, parse_mode=parse_mode),
					reply_markup=reply_markup,
					**kwargs
				)
			_store_cached_file_id(cache_key, sent)
			return sent
		except Exception as e:
			logger.warning(f"Failed to edit_media with opened file: {e}. Trying raw input.", exc_info=True)

	try:
		sent = await message.edit_media(
			media=InputMediaPhoto(photo, caption=caption, parse_mode=parse_mode),
			reply_markup=reply_markup,
			**kwargs
		)
		_store_cached_file_id(cache_key, sent)
		return sent
	except FloodWait as e:
		wait_time = int(getattr(e, "value", 1) or 1)
		logger.warning(f"FloodWait encountered during edit_media: sleeping for {wait_time}s")
		await asyncio.sleep(wait_time)
		sent = await message.edit_media(
			media=InputMediaPhoto(photo, caption=caption, parse_mode=parse_mode),
			reply_markup=reply_markup,
			**kwargs
		)
		_store_cached_file_id(cache_key, sent)
		return sent
	except Exception as e:
		logger.warning(f"Failed to edit_media: {e}. Trying edit_caption instead.", exc_info=True)
		try:
			return await message.edit_caption(caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		except Exception as e2:
			logger.error(f"edit_caption fallback also failed: {e2}", exc_info=True)
			return None


async def safe_edit_caption(message, caption: str, reply_markup=None, parse_mode=ParseMode.HTML, **kwargs):
	"""Edits message caption safely. Falls back to edit_text if editing caption is not supported."""
	try:
		return await message.edit_caption(caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
	except FloodWait as e:
		wait_time = int(getattr(e, "value", 1) or 1)
		logger.warning(f"FloodWait encountered during edit_caption: sleeping for {wait_time}s")
		await asyncio.sleep(wait_time)
		return await message.edit_caption(caption=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
	except Exception as e:
		logger.warning(f"Failed to edit_caption: {e}. Trying edit_text instead.", exc_info=True)
		try:
			return await message.edit_text(text=caption, reply_markup=reply_markup, parse_mode=parse_mode, **kwargs)
		except Exception as e2:
			logger.error(f"edit_text fallback also failed: {e2}", exc_info=True)
			return None




