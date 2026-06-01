import logging
from pyrogram.errors import FloodWait

logger = logging.getLogger(__name__)


async def safe_send_message(client, chat_id: int | str, text: str, **kwargs):
	"""Sends a message safely with error handling and retry logic for FloodWait."""
	try:
		return await client.send_message(chat_id, text, **kwargs)
	except FloodWait as e:
		import asyncio

		wait_time = int(getattr(e, "value", 1) or 1)
		logger.warning(f"FloodWait encountered: sleeping for {wait_time}s")
		await asyncio.sleep(wait_time)
		return await client.send_message(chat_id, text, **kwargs)
	except Exception as e:
		logger.error(f"Failed to send message to {chat_id}: {e}", exc_info=True)
		return None
