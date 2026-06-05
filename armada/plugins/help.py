from armada.__init__ import InlineKeyboardButton, InlineKeyboardMarkup, bot, filters, logger
from armada.resources.texts.others import HELP_MAIN_TEXT, HELP_BASIC_TEXT, HELP_ADVANCED_TEXT, HELP_OTHERS_TEXT
from armada.utils.access_gate import enforce_access
from armada.utils.ui_transition import pulse_ui
from armada.utils.message_safe import safe_reply_photo, safe_edit_caption


def _help_main_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup(
		[
			[InlineKeyboardButton("⌈ ʙᴀsɪᴄ ᴄᴏᴍᴍᴀɴᴅs ⌋", callback_data="help:basic")],
			[InlineKeyboardButton("⌈ ᴀᴅᴠᴀɴᴄᴇᴅ ᴄᴏᴍᴍᴀɴᴅs ⌋", callback_data="help:advanced")],
			[InlineKeyboardButton("⌈ ᴍᴏʀᴇ ⌋", callback_data="help:others")],
			[InlineKeyboardButton("⌈ ᴄʟᴏsᴇ ⌋", callback_data="close")],
		]
	)


@bot.on_message(filters.private & filters.command("help"))
async def help_command(client, message):
	print("HELP HANDLER FIRED", flush=True)
	logger.info(
		"[CMD] /help user=%s chat=%s",
		getattr(getattr(message, "from_user", None), "id", None),
		getattr(getattr(message, "chat", None), "id", None),
	)
	if not await enforce_access(client, message):
		return
	await pulse_ui(client, getattr(getattr(message, "chat", None), "id", None), 0.45)
	
	from pyrogram.enums import ParseMode
	from armada.utils.proofs import get_proof_channel_link

	url, button_text = await get_proof_channel_link()
	help_text = HELP_MAIN_TEXT
	keyboard = _help_main_keyboard()
	if url:
		help_text += (
			"\n\n━━━━━━━━━━━━━━\n\n"
			"<b>📸 Proof Channel</b>\n\n"
			"View completed withdrawals and delivery confirmations."
		)
		rows = list(keyboard.inline_keyboard)
		rows.insert(0, [InlineKeyboardButton(button_text, url=url)])
		keyboard = InlineKeyboardMarkup(rows)

	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "start_banner.png")
	await safe_reply_photo(message, photo_path, caption=help_text, reply_markup=keyboard)


@bot.on_callback_query(filters.regex(r"^help:(basic|advanced|others)$"))
async def help_callbacks(client, query):
	if not await enforce_access(client, query):
		return
	data = query.data.split(":", 1)[1]
	await query.answer()
	if data == "basic":
		await safe_edit_caption(query.message, HELP_BASIC_TEXT, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="help:back")]]))
	elif data == "advanced":
		await safe_edit_caption(query.message, HELP_ADVANCED_TEXT, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="help:back")]]))
	elif data == "others":
		await safe_edit_caption(query.message, HELP_OTHERS_TEXT, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="help:back")]]))


@bot.on_callback_query(filters.regex("^help:back$"))
async def help_back_callback(client, query):
	if not await enforce_access(client, query):
		return
	await query.answer()

	from armada.utils.proofs import get_proof_channel_link

	url, button_text = await get_proof_channel_link()
	help_text = HELP_MAIN_TEXT
	keyboard = _help_main_keyboard()
	if url:
		help_text += (
			"\n\n━━━━━━━━━━━━━━\n\n"
			"<b>📸 Proof Channel</b>\n\n"
			"View completed withdrawals and delivery confirmations."
		)
		rows = list(keyboard.inline_keyboard)
		rows.insert(0, [InlineKeyboardButton(button_text, url=url)])
		keyboard = InlineKeyboardMarkup(rows)

	await safe_edit_caption(query.message, help_text, reply_markup=keyboard)
