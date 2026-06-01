from armada.__init__ import bot, filters, logger
from armada.plugins.start import _ensure_user, _render_dashboard


@bot.on_message(filters.private & filters.command("dashboard"))
async def dashboard_command(client, message):
	logger.info(
		"[CMD] /dashboard user=%s chat=%s",
		getattr(getattr(message, "from_user", None), "id", None),
		getattr(getattr(message, "chat", None), "id", None),
	)
	await _ensure_user(client, message)
	await _render_dashboard(client, message)
