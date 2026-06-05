import os
from pyrogram.enums import ParseMode
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from armada.__init__ import bot, filters, logger, users_collection, orders_collection
from armada.utils.auth import is_emperor
from armada.utils.access_gate import enforce_access
from armada.utils.stats_helper import get_total_bot_stats, get_emperor_stats
from armada.utils.formatters import format_total_bot_stats
from armada.utils.ui_labels import BTN_CLOSE, BTN_BACK, BTN_REFRESH
from armada.utils.ui_transition import pulse_ui
from armada.utils.panel_client import PanelClient


# =========================
# Category Selection Page Generator
# =========================
def get_emperor_stats_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("⌈ 🤖 ʙᴏᴛ ⌋", callback_data="stats:bot"),
                InlineKeyboardButton("⌈ ⚡ ᴘᴀɴᴇʟ ⌋", callback_data="stats:panel"),
            ],
            [
                InlineKeyboardButton(BTN_CLOSE, callback_data="close")
            ]
        ]
    )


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
                    [InlineKeyboardButton(BTN_REFRESH, callback_data="stats")],
                    [InlineKeyboardButton(BTN_CLOSE, callback_data="close")],
                ]
            ),
        )
        return

    await message.reply(
        "⌈ 📊 ᴇᴍᴘᴇʀᴏʀ sᴛᴀᴛs ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>Select a category.</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=get_emperor_stats_markup(),
    )


# =========================
# Normal User Refresh Callback
# =========================
@bot.on_callback_query(filters.regex(r"^stats$"))
async def stats_normal_refresh_callback(client, callback_query):
    user_id = int(callback_query.from_user.id)
    if await is_emperor(user_id):
        await callback_query.answer()
        return

    total_stats = await get_total_bot_stats()
    try:
        await callback_query.message.edit_text(
            format_total_bot_stats(total_stats),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton(BTN_REFRESH, callback_data="stats:total")],
                    [InlineKeyboardButton("⌈ 🧹 ᴄʟᴇᴀɴᴜᴘ ⌋", callback_data="stats:users")],
                    [InlineKeyboardButton(BTN_CLOSE, callback_data="close")],
                ]
            ),
        )
    except Exception:
        pass
    await callback_query.answer()


# =========================
# Emperor Stats Menu / Back Callbacks
# =========================
@bot.on_callback_query(filters.regex(r"^stats:menu$") | filters.regex(r"^stats:back$"))
async def stats_menu_callback(client, callback_query):
    user_id = int(callback_query.from_user.id)
    if not await is_emperor(user_id):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    try:
        await callback_query.message.edit_text(
            "⌈ 📊 ᴇᴍᴘᴇʀᴏʀ sᴛᴀᴛs ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "<b>Select a category.</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=get_emperor_stats_markup(),
        )
    except Exception:
        pass
    await callback_query.answer()


# =========================
# Emperor Bot Section Callback
# =========================
@bot.on_callback_query(filters.regex(r"^stats:bot$"))
async def stats_bot_callback(client, callback_query):
    user_id = int(callback_query.from_user.id)
    if not await is_emperor(user_id):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    data = await get_emperor_stats()
    total_orders = await orders_collection.count_documents({})
    conversion_rate = data.get("conversion_rate", 0.0)

    text = (
        "⌈ 🤖 ʙᴏᴛ ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>📊 Community Stats</b>\n\n"
        f"👥 Users          {data.get('total_users_count', 0):,}\n"
        f"👥 Referrals      {data.get('total_referrals', 0):,}\n"
        f"🎲 Bonus Claims   {data.get('bonus_claims', 0):,}\n"
        f"📦 Orders         {total_orders:,}\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>📊 Platform Stats</b>\n\n"
        f"❤️ Likes Distributed   {data.get('hearts_distributed', 0):,}\n"
        f"👀 Views Distributed   {data.get('eyes_distributed', 0):,}\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>📈 Activity</b>\n\n"
        f"📈 Conversion Rate     {conversion_rate}%\n"
    )

    try:
        await callback_query.message.edit_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(BTN_BACK, callback_data="stats:menu"),
                        InlineKeyboardButton(BTN_REFRESH, callback_data="stats:bot"),
                    ],
                    [
                        InlineKeyboardButton(BTN_CLOSE, callback_data="close")
                    ]
                ]
            )
        )
    except Exception:
        pass
    await callback_query.answer()


# =========================
# Emperor Panel Section Callback
# =========================
@bot.on_callback_query(filters.regex(r"^stats:panel$"))
async def stats_panel_callback(client, callback_query):
    user_id = int(callback_query.from_user.id)
    if not await is_emperor(user_id):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    # 1. Fetch live panel information
    api_available = False
    balance_res = {}
    services_res = []

    try:
        panel_client = PanelClient()
        balance_res = await panel_client.balance()
        services_res = await panel_client.services()

        # Check for errors in dict response from balance/services
        if isinstance(balance_res, dict) and ("error" in balance_res or "http_error" in balance_res):
            raise Exception("API error")
        if isinstance(services_res, dict) and ("error" in services_res or "http_error" in services_res):
            raise Exception("API error")
        
        # SMM Panel API services response must be a list
        if isinstance(services_res, list):
            api_available = True
    except Exception as e:
        logger.warning("Panel API is unavailable during stats query: %s", e)
        api_available = False

    # 2. Retrieve configured service IDs
    likes_service_id = os.getenv("LIKES_SERVICE_ID")
    views_service_id = os.getenv("VIEWS_SERVICE_ID")

    hearts_service = None
    eyes_service = None

    if api_available and services_res:
        for s in services_res:
            if not isinstance(s, dict):
                continue
            s_id = str(s.get("service", ""))
            if likes_service_id and s_id == str(likes_service_id):
                hearts_service = s
            if views_service_id and s_id == str(views_service_id):
                eyes_service = s

    # 3. Calculate Outstanding Liabilities from local user balances
    cursor_liability = users_collection.aggregate([
        {"$group": {
            "_id": None,
            "total_hearts": {"$sum": "$hearts"},
            "total_eyes": {"$sum": "$eyes"}
        }}
    ])
    res_liability = await cursor_liability.to_list(1)
    total_hearts_balance = res_liability[0]["total_hearts"] if res_liability else 0
    total_eyes_balance = res_liability[0]["total_eyes"] if res_liability else 0

    # 4. Count Local MongoDB Orders by Status
    pending = await orders_collection.count_documents({"status": {"$in": ["Pending", "VerificationRequired"]}})
    processing = await orders_collection.count_documents({"status": {"$in": ["Processing", "Partial"]}})
    completed = await orders_collection.count_documents({"status": "Completed"})
    failed = await orders_collection.count_documents({"status": {"$in": ["Failed", "Canceled", "Cancelled"]}})

    # 5. Format display sections
    text_lines = ["⌈ ⚡ ᴘᴀɴᴇʟ ⌋\n\n", "━━━━━━━━━━━━━━\n\n"]

    if api_available:
        currency = balance_res.get("currency", "$")
        balance_val = balance_res.get("balance", "0.00")
        try:
            val_float = float(balance_val)
            if currency == "USD" or currency == "$":
                val_float = val_float * 83.0
            balance_val = f"{val_float:.2f}"
        except (ValueError, TypeError):
            pass
        currency = "₹"

        text_lines.append(
            "<b>⚡ Panel Status</b>\n\n"
            f"💰 Balance        {currency}{balance_val}\n\n"
            "━━━━━━━━━━━━━━\n\n"
        )

        # Likes Service Section
        if likes_service_id:
            text_lines.append("<b>❤️ Likes Service</b>\n\n")
            if hearts_service:
                text_lines.append(
                    f"🆔 ID             {likes_service_id}\n"
                    f"💵 Rate           {hearts_service.get('rate')}\n"
                    f"📉 Min            {hearts_service.get('min')}\n"
                    f"📈 Max            {hearts_service.get('max')}\n\n"
                )
            else:
                text_lines.append(
                    f"🆔 ID             {likes_service_id}\n"
                    "⚠️ Status          Not Found\n\n"
                )
            text_lines.append("━━━━━━━━━━━━━━\n\n")

        # Views Service Section
        if views_service_id:
            text_lines.append("<b>👀 Views Service</b>\n\n")
            if eyes_service:
                text_lines.append(
                    f"🆔 ID             {views_service_id}\n"
                    f"💵 Rate           {eyes_service.get('rate')}\n"
                    f"📉 Min            {eyes_service.get('min')}\n"
                    f"📈 Max            {eyes_service.get('max')}\n\n"
                )
            else:
                text_lines.append(
                    f"🆔 ID             {views_service_id}\n"
                    "⚠️ Status          Not Found\n\n"
                )
            text_lines.append("━━━━━━━━━━━━━━\n\n")
    else:
        text_lines.append(
            "<b>⚠️ Panel API</b>\n\n"
            "API Status        Unavailable\n\n"
            "━━━━━━━━━━━━━━\n\n"
        )

    # Local Orders Section
    text_lines.append(
        "<b>📦 Orders</b>\n\n"
        f"⏳ Pending        {pending}\n"
        f"⚙️ Processing     {processing}\n"
        f"✅ Completed      {completed}\n"
        f"❌ Failed         {failed}\n\n"
        "━━━━━━━━━━━━━━\n\n"
    )

    # Liability Section
    text_lines.append(
        "<b>📈 Total User Balances</b>\n\n"
        f"❤️ Likes          {total_hearts_balance:,}\n"
        f"👀 Views          {total_eyes_balance:,}"
    )

    text = "".join(text_lines)

    try:
        await callback_query.message.edit_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(BTN_BACK, callback_data="stats:menu"),
                        InlineKeyboardButton(BTN_REFRESH, callback_data="stats:panel"),
                    ],
                    [
                        InlineKeyboardButton(BTN_CLOSE, callback_data="close")
                    ]
                ]
            )
        )
    except Exception:
        pass
    await callback_query.answer()
