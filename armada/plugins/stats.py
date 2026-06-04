from armada.__init__ import bot, filters, InlineKeyboardMarkup, InlineKeyboardButton, logger
from armada.utils.auth import is_emperor
from armada.utils.access_gate import enforce_access
from armada.utils.stats_helper import get_total_bot_stats, get_emperor_stats
from armada.utils.formatters import format_total_bot_stats, format_user_stats_panel
from armada.utils.ui_labels import BTN_CLOSE
from armada.utils.ui_transition import pulse_ui
from pyrogram.enums import ParseMode


# =========================
# /stats command
# =========================
@bot.on_message(filters.command("stats"))
async def stats_command(client, message):
    print("STATS HANDLER FIRED", flush=True)
    logger.info(
        "[CMD] /stats user=%s chat=%s",
        getattr(getattr(message, "from_user", None), "id", None),
        getattr(getattr(message, "chat", None), "id", None),
    )
    if not await enforce_access(client, message):
        return

    user = getattr(message, "from_user", None)
    if not user:
        return

    user_id = int(user.id)
    await pulse_ui(client, getattr(getattr(message, "chat", None), "id", None), 0.5)

    if not await is_emperor(user_id):
        total_stats = await get_total_bot_stats()
        await message.reply(
            format_total_bot_stats(total_stats),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("🔄 Refresh", callback_data="stats")],
                    [InlineKeyboardButton(BTN_CLOSE, callback_data="close")],
                ]
            ),
        )
        return

    emperor_stats = await get_emperor_stats()
    await message.reply(
        format_user_stats_panel(emperor_stats),
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("🔄 Refresh", callback_data="stats:total")],
                [InlineKeyboardButton("🧹 Cleanup Users", callback_data="stats:users")],
                [InlineKeyboardButton(BTN_CLOSE, callback_data="close")],
            ]
        ),
    )
