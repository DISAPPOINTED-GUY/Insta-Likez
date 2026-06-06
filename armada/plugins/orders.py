import math
from datetime import datetime, timezone
from pyrogram.enums import ParseMode
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from armada.__init__ import bot, filters, logger, orders_collection, users_collection
from armada.utils.access_gate import enforce_access
from armada.utils.formatters import _format_ist_datetime
from armada.utils.ui_labels import BTN_CLOSE, BTN_BACK, BTN_REFRESH, BTN_PREV, BTN_NEXT
from armada.utils.message_safe import safe_reply_photo, safe_edit_message_media, safe_edit_caption


# =========================
# Helper: Relative Time String Parser
# =========================
def _get_relative_time_string(dt) -> str:
    if not dt:
        return ""
    
    # Handle string timestamp from legacy records
    if isinstance(dt, str):
        try:
            # Try parsing ISO timestamp format
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except Exception:
            try:
                # Try standard strftime representation from print/log formats
                dt = datetime.strptime(dt, "%Y-%m-%d %H:%M:%S")
            except Exception:
                return ""

    if getattr(dt, "tzinfo", None) is None:
        dt = dt.replace(tzinfo=timezone.utc)
        
    now = datetime.now(timezone.utc)
    diff = now - dt
    diff_seconds = int(diff.total_seconds())
    
    if diff_seconds < 0:
        return ""
        
    if diff_seconds < 60:
        return f"({diff_seconds}s ago)"
    
    diff_minutes = diff_seconds // 60
    if diff_minutes < 60:
        return f"({diff_minutes}m ago)"
        
    diff_hours = diff_minutes // 60
    if diff_hours < 24:
        return f"({diff_hours}h ago)"
        
    diff_days = diff_hours // 24
    return f"({diff_days}d ago)"


# =========================
# Helper: Status Display Mapper
# =========================
def _get_status_display(status: str) -> str:
    status = str(status or "").strip()
    if status == "Pending":
        return "🟡 Pending"
    elif status == "Processing":
        return "🔵 Processing"
    elif status == "Completed":
        return "🟢 Completed"
    elif status == "Failed":
        return "🔴 Failed"
    else:
        # Gracefully handle other/unknown statuses
        return f"⚪ {status}" if status else "⚪ Unknown"


# =========================
# Helper: Render Paginated Orders Page
# =========================
async def _render_orders_page(user_id: int, page: int = 1) -> tuple[str, InlineKeyboardMarkup]:
    user_id = int(user_id)
    page = int(page)
    limit = 10
    skip = (page - 1) * limit

    # Query matching integer or string user_id for legacy compatibility
    user_query = {"$or": [{"user_id": user_id}, {"user_id": str(user_id)}]}
    total_orders = await orders_collection.count_documents(user_query)

    # Empty State Page
    if total_orders == 0:
        text = (
            "⌈ 📦 ᴏʀᴅᴇʀs ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "No orders are available for this account.\n\n"
            "Create a withdrawal request to begin tracking activity."
        )
        markup = InlineKeyboardMarkup([[InlineKeyboardButton(BTN_CLOSE, callback_data="close")]])
        return text, markup

    # Calculate pages
    total_pages = math.ceil(total_orders / limit)
    if total_pages < 1:
        total_pages = 1
    if page < 1:
        page = 1
    if page > total_pages:
        page = total_pages

    # Count database statuses
    completed = await orders_collection.count_documents({
        "$and": [user_query, {"status": "Completed"}]
    })
    processing = await orders_collection.count_documents({
        "$and": [user_query, {"status": {"$in": ["Processing", "Partial"]}}]
    })
    pending = await orders_collection.count_documents({
        "$and": [user_query, {"status": {"$in": ["Pending", "VerificationRequired"]}}]
    })
    failed = await orders_collection.count_documents({
        "$and": [user_query, {"status": {"$in": ["Failed", "Canceled", "Cancelled"]}}]
    })

    # Fetch orders sorted by created_at DESC
    cursor = orders_collection.find(user_query).sort("created_at", -1).skip(skip).limit(limit)
    orders = await cursor.to_list(None)

    # Format message text
    text = (
        "⌈ 📦 ᴏʀᴅᴇʀs ⌋\n\n"
        "<b>📊 Orders Status</b>\n"
        f"📦 Total : <b>{total_orders:,}</b>\n\n"
        f"🟢 Completed : <b>{completed:,}</b>\n"
        f"🔵 Processing : <b>{processing:,}</b>\n"
        f"🟡 Pending : <b>{pending:,}</b>\n"
        f"🔴 Failed : <b>{failed:,}</b>\n\n"
        "━━━━━━━━━━━━━━\n\n"
        f"<i>Page {page} / {total_pages}</i>"
    )

    # Generate keyboard buttons (2 columns)
    keyboard_buttons = []
    row = []
    for order in orders:
        o_id = order.get("order_id")
        if not o_id:
            continue
        row.append(InlineKeyboardButton(f"⌈ #{o_id} ⌋", callback_data=f"orders:view:{o_id}:{page}"))
        if len(row) == 2:
            keyboard_buttons.append(row)
            row = []
    if row:
        keyboard_buttons.append(row)

    # Add navigation buttons row
    nav_row = []
    if page > 1:
        nav_row.append(InlineKeyboardButton(BTN_PREV, callback_data=f"orders:list:{page - 1}"))
    if page < total_pages:
        nav_row.append(InlineKeyboardButton(BTN_NEXT, callback_data=f"orders:list:{page + 1}"))
    if nav_row:
        keyboard_buttons.append(nav_row)

    # Add close button
    keyboard_buttons.append([InlineKeyboardButton(BTN_CLOSE, callback_data="close")])
    markup = InlineKeyboardMarkup(keyboard_buttons)
    
    return text, markup


# =========================
# Helper: Render Order Details Screen
# =========================
async def _render_order_details(user_id: int, order_id: str, page: int) -> tuple[str, InlineKeyboardMarkup]:
    # Fetch order record
    order = await orders_collection.find_one({"order_id": str(order_id)})
    
    # Security check: Must exist and belong to the requesting user
    if not order or int(order.get("user_id", 0)) != int(user_id):
        text = (
            "⌈ 🚫 ɴᴏᴛ ғᴏᴜɴᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "The requested order could not be located."
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(BTN_BACK, callback_data=f"orders:list:{page}")],
            [InlineKeyboardButton(BTN_CLOSE, callback_data="close")]
        ])
        return text, markup

    # Parse fields supporting legacy format
    raw_asset = str(order.get("asset") or order.get("type") or "").lower()
    if "like" in raw_asset or "heart" in raw_asset:
        asset_display = "❤️ Likes"
    elif "view" in raw_asset or "eye" in raw_asset:
        asset_display = "👀 Views"
    else:
        asset_display = "⚪ Unknown"

    status_display = _get_status_display(order.get("status"))

    # Format Details Page Header
    text_lines = [
        "⌈ 📦 ᴏʀᴅᴇʀ ᴅᴇᴛᴀɪʟs ⌋\n\n"
        "<b>📦 Order Details</b>\n"
        f"ID : <code>{order_id}</code>\n"
        f"Asset : {asset_display}  Qty : <b>{order.get('quantity', 0):,}</b>\n"
        f"Status : {status_display}\n"
    ]

    # Dynamically display Activity Timeline if available
    created_at_raw = order.get("created_at")
    updated_at_raw = order.get("updated_at")
    if created_at_raw or updated_at_raw:
        text_lines.append("━━━━━━━━━━━━━━\n\n<b>🕒 Timeline</b>\n")
        if created_at_raw:
            created_at_str = _format_ist_datetime(created_at_raw)
            relative_age = _get_relative_time_string(created_at_raw)
            text_lines.append(f"<b>Created :</b> {created_at_str} {relative_age}\n")
        if updated_at_raw:
            updated_at_str = _format_ist_datetime(updated_at_raw)
            text_lines.append(f"<b>Updated :</b> {updated_at_str}\n")

    # Dynamically display Status History newest entry if available
    history = order.get("status_history")
    if history and isinstance(history, list) and len(history) > 0:
        try:
            newest = history[-1]
            h_status = newest.get("status")
            h_time_raw = newest.get("time")
            if h_status and h_time_raw:
                h_time_str = _format_ist_datetime(h_time_raw)
                text_lines.append(
                    "━━━━━━━━━━━━━━\n\n"
                    f"<b>🔄 Latest :</b> {h_status}\n"
                    f"<b>Time :</b> {h_time_str}\n"
                )
        except Exception:
            pass

    text = "".join(text_lines)

    # Keyboard layout
    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(BTN_REFRESH, callback_data=f"orders:refresh:{order_id}:{page}"),
            InlineKeyboardButton(BTN_BACK, callback_data=f"orders:list:{page}")
        ],
        [InlineKeyboardButton(BTN_CLOSE, callback_data="close")]
    ])

    return text, markup


# =========================
# Text/Command Handlers
# =========================
@bot.on_message(filters.private & (filters.regex(r"^⌈ 📦 ᴏʀᴅᴇʀs ⌋$") | filters.command("orders")))
async def orders_handler(client, message):
    user = getattr(message, "from_user", None)
    if not user:
        return
    if not await enforce_access(client, message):
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, message.chat.id)

    user_query = {"$or": [{"user_id": user.id}, {"user_id": str(user.id)}]}
    total_orders = await orders_collection.count_documents(user_query)
    text, markup = await _render_orders_page(user.id, page=1)
    
    import os
    img_name = "orders.png" if total_orders == 0 else "choose_order.jpeg"
    photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", img_name)
    await safe_reply_photo(message, photo_path, caption=text, reply_markup=markup)


# =========================
# Callback Handlers
# =========================
@bot.on_callback_query(filters.regex(r"^orders:list:(\d+)$"))
async def orders_list_callback(client, callback_query):
    user = getattr(callback_query, "from_user", None)
    if not user:
        return

    user_query = {"$or": [{"user_id": user.id}, {"user_id": str(user.id)}]}
    total_orders = await orders_collection.count_documents(user_query)
    page = int(callback_query.matches[0].group(1))
    text, markup = await _render_orders_page(user.id, page=page)
    
    import os
    img_name = "orders.png" if total_orders == 0 else "choose_order.jpeg"
    photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", img_name)
    await safe_edit_message_media(callback_query.message, photo_path, caption=text, reply_markup=markup)
    await callback_query.answer()


@bot.on_callback_query(filters.regex(r"^orders:view:(\w+):(\d+)$"))
async def orders_view_callback(client, callback_query):
    user = getattr(callback_query, "from_user", None)
    if not user:
        return

    order_id = callback_query.matches[0].group(1)
    page = int(callback_query.matches[0].group(2))
    
    text, markup = await _render_order_details(user.id, order_id, page=page)
    
    order = await orders_collection.find_one({"order_id": str(order_id)})
    status = str(order.get("status") if order else "").lower()
    import os
    if status in ["failed", "canceled", "cancelled"]:
        photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_failed+refunded.png")
    else:
        photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_processing_created.png")
        
    await safe_edit_message_media(callback_query.message, photo_path, caption=text, reply_markup=markup)
    await callback_query.answer()


@bot.on_callback_query(filters.regex(r"^orders:refresh:(\w+):(\d+)$"))
async def orders_refresh_callback(client, callback_query):
    user = getattr(callback_query, "from_user", None)
    if not user:
        return

    order_id = callback_query.matches[0].group(1)
    page = int(callback_query.matches[0].group(2))
    
    text, markup = await _render_order_details(user.id, order_id, page=page)
    
    order = await orders_collection.find_one({"order_id": str(order_id)})
    status = str(order.get("status") if order else "").lower()
    import os
    if status in ["failed", "canceled", "cancelled"]:
        photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_failed+refunded.png")
    else:
        photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_processing_created.png")
        
    await safe_edit_message_media(callback_query.message, photo_path, caption=text, reply_markup=markup)
    await callback_query.answer("🔄 Order details reloaded.")
