from pyrogram.types import ReplyKeyboardMarkup, KeyboardButton
from armada.__init__ import InlineKeyboardButton, InlineKeyboardMarkup


def get_persistent_keyboard() -> ReplyKeyboardMarkup:
	return ReplyKeyboardMarkup(
		[
			[KeyboardButton("🎲 Daily Bonus"), KeyboardButton("👥 Referrals")],
			[KeyboardButton("📊 Dashboard"), KeyboardButton("ℹ️ Help")],
		],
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
			[InlineKeyboardButton("🛡️ Force Sub Manager", callback_data="emperor:force_sub_main")],
			[InlineKeyboardButton("❌ Close", callback_data="close")],
		]
	)


def get_back_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back_dashboard")]])
