from armada.__init__ import InlineKeyboardButton, InlineKeyboardMarkup, bot, filters, logger
from armada.resources.texts.others import HELP_MAIN_TEXT, HELP_BASIC_TEXT, HELP_ADVANCED_TEXT, HELP_OTHERS_TEXT
from armada.utils.access_gate import enforce_access
from armada.utils.ui_transition import pulse_ui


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
	await message.reply(HELP_MAIN_TEXT, reply_markup=_help_main_keyboard())


@bot.on_callback_query(filters.regex(r"^help:(basic|advanced|others)$"))
async def help_callbacks(client, query):
	if not await enforce_access(client, query):
		return
	data = query.data.split(":", 1)[1]
	await query.answer()
	if data == "basic":
		await query.message.edit_text(HELP_BASIC_TEXT, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="help:back")]]))
	elif data == "advanced":
		await query.message.edit_text(HELP_ADVANCED_TEXT, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="help:back")]]))
	elif data == "others":
		await query.message.edit_text(HELP_OTHERS_TEXT, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="help:back")]]))


@bot.on_callback_query(filters.regex("^help:back$"))
async def help_back_callback(client, query):
	if not await enforce_access(client, query):
		return
	await query.answer()
	await query.message.edit_text(HELP_MAIN_TEXT, reply_markup=_help_main_keyboard())
