from pyrogram.types import ReplyKeyboardMarkup, KeyboardButton
from armada.__init__ import InlineKeyboardButton, InlineKeyboardMarkup


def get_persistent_keyboard(is_emperor: bool = False) -> ReplyKeyboardMarkup:
	buttons = [
		[KeyboardButton("⌈ 🎲 ᴅᴀɪʟʏ ʙᴏɴᴜs ⌋"), KeyboardButton("⌈ 💰 ʙᴀʟᴀɴᴄᴇ ⌋"), KeyboardButton("⌈ 👥 ʀᴇғᴇʀʀᴀʟs ⌋")],
		[KeyboardButton("⌈ 📊 sᴛᴀᴛs ⌋"), KeyboardButton("⌈ 📦 ᴏʀᴅᴇʀs ⌋"), KeyboardButton("⌈ 💸 ᴡɪᴛʜᴅʀᴀᴡ ⌋")],
		[KeyboardButton("⌈ 🎁 ʀᴇᴅᴇᴇᴍ ⌋"), KeyboardButton("⌈ ℹ️ ʜᴇʟᴘ ⌋")],
	]
	if is_emperor:
		buttons.append([KeyboardButton("⌈ ⚙️ ᴇᴍᴘᴇʀᴏʀ ᴘᴀɴᴇʟ ⌋")])
		
	return ReplyKeyboardMarkup(
		buttons,
		resize_keyboard=True,
		is_persistent=True
	)


def get_dashboard_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup(
		[
			[InlineKeyboardButton("💸 Withdraw", callback_data="withdraw")],
			[InlineKeyboardButton("💰 Balance", callback_data="balance")],
			[InlineKeyboardButton("📢 Withdrawal Proofs", callback_data="proofs")],
		]
	)


def get_emperor_dashboard_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup(
		[
			[InlineKeyboardButton("⌈ 🛡️ ғᴏʀᴄᴇ sᴜʙ ᴍᴀɴᴀɢᴇʀ ⌋", callback_data="emperor:force_sub_main")],
			[InlineKeyboardButton("⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ ⌋", callback_data="emperor:broadcast")],
			[InlineKeyboardButton("⌈ 🎁 ɢɪғᴛs ⌋", callback_data="emperor:gifts")],
			[InlineKeyboardButton("⌈ 📦 ᴏʀᴅᴇʀs ⌋", callback_data="emperor:orders")],
			[InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="close")],
		]
	)


def get_back_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back_dashboard")]])
