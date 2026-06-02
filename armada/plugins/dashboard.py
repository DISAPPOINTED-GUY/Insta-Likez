from armada.__init__ import bot, filters, logger
from armada.plugins.start import _ensure_user, _render_dashboard
from armada.utils.access_gate import enforce_access


@bot.on_message(filters.private & filters.command("dashboard"))
async def dashboard_command(client, message):
	logger.info(
		"[CMD] /dashboard user=%s chat=%s",
		getattr(getattr(message, "from_user", None), "id", None),
		getattr(getattr(message, "chat", None), "id", None),
	)
	user_doc, _ = await _ensure_user(client, message)
	if not user_doc:
		return
	if not await enforce_access(client, message):
		return
	await _render_dashboard(client, message)
