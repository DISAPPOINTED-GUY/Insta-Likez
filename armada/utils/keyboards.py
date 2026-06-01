from armada.__init__ import InlineKeyboardButton, InlineKeyboardMarkup


def get_dashboard_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup(
		[
			[InlineKeyboardButton("👥 Invite Friends", callback_data="invite_friends")],
			[InlineKeyboardButton("🎲 Daily Bonus", callback_data="daily_bonus")],
			[InlineKeyboardButton("💸 Withdraw", callback_data="withdraw")],
			[InlineKeyboardButton("💰 Balance", callback_data="balance")],
			[InlineKeyboardButton("📢 Withdrawal Proofs", callback_data="proofs")],
		]
	)


def get_back_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back_dashboard")]])
