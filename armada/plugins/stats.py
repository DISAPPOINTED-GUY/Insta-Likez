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
from armada.utils.message_safe import safe_reply_photo, safe_edit_caption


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
    await pulse_ui(client, getattr(getattr(message, "chat", None), "id", None), 0.2)

    import os
    photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "stats.png")

    if not await is_emperor(user_id):
        total_stats = await get_total_bot_stats()
        await safe_reply_photo(
            message,
            photo_path,
            caption=format_total_bot_stats(total_stats),
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton(BTN_REFRESH, callback_data="stats")],
                    [InlineKeyboardButton(BTN_CLOSE, callback_data="close")],
                ]
            ),
        )
        return

    await safe_reply_photo(
        message,
        photo_path,
        caption=(
            "⌈ 📊 ᴇᴍᴘᴇʀᴏʀ sᴛᴀᴛs ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "<b>Select a category.</b>"
        ),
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
    await safe_edit_caption(
        callback_query.message,
        caption=format_total_bot_stats(total_stats),
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton(BTN_REFRESH, callback_data="stats")],
                [InlineKeyboardButton(BTN_CLOSE, callback_data="close")],
            ]
        ),
    )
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

    await safe_edit_caption(
        callback_query.message,
        caption=(
            "⌈ 📊 ᴇᴍᴘᴇʀᴏʀ sᴛᴀᴛs ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "<b>Select a category.</b>"
        ),
        reply_markup=get_emperor_stats_markup(),
    )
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
        "<b>👥 Community</b>\n\n"
        f"👥 Users : <b>{data.get('total_users_count', 0):,}</b>\n"
        f"👥 Active Users : <b>{data.get('active_users', 0):,}</b>\n"
        f"👥 Referrals : <b>{data.get('total_referrals', 0):,}</b>\n"
        f"🎲 Bonus Claims : <b>{data.get('bonus_claims', 0):,}</b>\n"
        f"📦 Orders : <b>{total_orders:,}</b>\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>📊 Distribution</b>\n\n"
        f"❤️ Likes : <b>{data.get('hearts_distributed', 0):,}</b>\n"
        f"👀 Views : <b>{data.get('eyes_distributed', 0):,}</b>\n\n"
        "━━━━━━━━━━━━━━\n\n"
        f"<b>📈 Conversion :</b> {conversion_rate}%"
    )

    await safe_edit_caption(
        callback_query.message,
        caption=text,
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

    # Calculate Total Quantities Withdrawn (non-failed orders)
    cursor_likes = orders_collection.aggregate([
        {"$match": {
            "$and": [
                {"$or": [
                    {"asset": {"$regex": "like|heart", "$options": "i"}},
                    {"type": {"$regex": "like|heart", "$options": "i"}}
                ]},
                {"status": {"$nin": ["Failed", "Canceled", "Cancelled"]}}
            ]
        }},
        {"$group": {
            "_id": None,
            "total": {"$sum": "$quantity"}
        }}
    ])
    res_likes = await cursor_likes.to_list(1)
    total_likes_withdrawn = res_likes[0]["total"] if res_likes else 0

    cursor_views = orders_collection.aggregate([
        {"$match": {
            "$and": [
                {"$or": [
                    {"asset": {"$regex": "view|eye", "$options": "i"}},
                    {"type": {"$regex": "view|eye", "$options": "i"}}
                ]},
                {"status": {"$nin": ["Failed", "Canceled", "Cancelled"]}}
            ]
        }},
        {"$group": {
            "_id": None,
            "total": {"$sum": "$quantity"}
        }}
    ])
    res_views = await cursor_views.to_list(1)
    total_views_withdrawn = res_views[0]["total"] if res_views else 0

    # 4. Count Local MongoDB Orders by Status
    pending = await orders_collection.count_documents({"status": {"$in": ["Pending", "VerificationRequired"]}})
    processing = await orders_collection.count_documents({"status": {"$in": ["Processing", "Partial"]}})
    completed = await orders_collection.count_documents({"status": "Completed"})
    failed = await orders_collection.count_documents({"status": {"$in": ["Failed", "Canceled", "Cancelled"]}})

    # 5. Format display sections
    text_lines = ["⌈ ⚡ ᴘᴀɴᴇʟ ⌋\n\n"]

    if api_available:
        from armada.__init__ import USD_TO_INR_RATE
        currency = str(balance_res.get("currency", "$") or "$").strip()
        balance_val = balance_res.get("balance", "0.00")
        display_currency = currency
        try:
            val_float = float(balance_val)
            if currency.upper() == "USD" or currency == "$":
                val_float = val_float * USD_TO_INR_RATE
                display_currency = "₹"
            elif currency.upper() == "INR":
                display_currency = "₹"
            balance_val = f"{val_float:.2f}"
        except (ValueError, TypeError):
            pass

        text_lines.append(
            f"<b>💰 Panel Balance :</b> <b>{display_currency}{balance_val}</b>\n\n"
            "━━━━━━━━━━━━━━\n\n"
        )

        # Likes Service Section
        if likes_service_id:
            if hearts_service:
                text_lines.append(
                    f"<b>❤️ Likes Service</b>\n"
                    f"ID : <code>{likes_service_id}</code>  Rate : <b>{hearts_service.get('rate')}</b>  Min : {hearts_service.get('min')}  Max : {hearts_service.get('max')}\n\n"
                )
            else:
                text_lines.append(
                    f"<b>❤️ Likes Service</b>\n"
                    f"ID : <code>{likes_service_id}</code>  <i>⚠️ Not Found</i>\n\n"
                )

        # Views Service Section
        if views_service_id:
            if eyes_service:
                text_lines.append(
                    f"<b>👀 Views Service</b>\n"
                    f"ID : <code>{views_service_id}</code>  Rate : <b>{eyes_service.get('rate')}</b>  Min : {eyes_service.get('min')}  Max : {eyes_service.get('max')}\n\n"
                )
            else:
                text_lines.append(
                    f"<b>👀 Views Service</b>\n"
                    f"ID : <code>{views_service_id}</code>  <i>⚠️ Not Found</i>\n\n"
                )

        if likes_service_id or views_service_id:
            text_lines.append("━━━━━━━━━━━━━━\n\n")
    else:
        text_lines.append(
            "<b>⚠️ Panel API :</b> <i>Unavailable</i>\n\n"
            "━━━━━━━━━━━━━━\n\n"
        )

    # Local Orders Section
    text_lines.append(
        "<b>📦 Orders</b>\n\n"
        f"🟢 Completed : <b>{completed:,}</b>\n"
        f"🔵 Processing : <b>{processing:,}</b>\n"
        f"🟡 Pending : <b>{pending:,}</b>\n"
        f"🔴 Failed : <b>{failed:,}</b>\n\n"
        f"❤️ Total Likes Withdrawn : <b>{total_likes_withdrawn:,}</b>\n"
        f"👀 Total Views Withdrawn : <b>{total_views_withdrawn:,}</b>\n\n"
        "━━━━━━━━━━━━━━\n\n"
    )

    # Total User Balances Section
    text_lines.append(
        "<b>📈 Total User Balances</b>\n"
        f"❤️ Likes : <b>{total_hearts_balance:,}</b>  👀 Views : <b>{total_eyes_balance:,}</b>"
    )

    text = "".join(text_lines)

    await safe_edit_caption(
        callback_query.message,
        caption=text,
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
    await callback_query.answer()
