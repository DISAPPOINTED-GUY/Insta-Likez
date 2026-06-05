from armada.__init__ import bot, filters, logger
from armada.utils.auth import is_emperor
from armada.utils.keyboards import get_emperor_dashboard_keyboard


@bot.on_message(filters.private & filters.command("dashboard"))
async def dashboard_command(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		return
	user_id = int(user.id)
	
	logger.info("[CMD] /dashboard user=%s", user_id)
	
	if not await is_emperor(user_id):
		await message.reply("🚫 Emperor access required.")
		return

	text = (
		"⌈ ⚙️ ᴇᴍᴘᴇʀᴏʀ ᴘᴀɴᴇʟ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Welcome to the management panel.\n"
		"Use the buttons below to manage bot configuration."
	)
	await message.reply(text, reply_markup=get_emperor_dashboard_keyboard())
