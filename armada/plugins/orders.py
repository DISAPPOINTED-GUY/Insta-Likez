import math
from html import escape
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
        return f"⚪ {status}" if status else "⚪ Unknown"


# =========================
# Helper: Render Paginated Orders Page
# =========================
async def _render_orders_page(user_id: int, page: int = 1, target_user_id: int | None = None, is_emperor_context: bool = False) -> tuple[str, InlineKeyboardMarkup]:
    user_id = int(user_id)
    page = int(page)
    limit = 10
    skip = (page - 1) * limit

    query_user_id = target_user_id if target_user_id is not None else user_id
    # Query matching integer or string user_id for legacy compatibility
    user_query = {"$or": [{"user_id": query_user_id}, {"user_id": str(query_user_id)}]}
    total_orders = await orders_collection.count_documents(user_query)

    # Empty State Page
    if total_orders == 0:
        name_str = ""
        if target_user_id is not None:
            from armada.database.users import get_user
            target_user = await get_user(target_user_id)
            if target_user:
                username = target_user.get("username") or ""
                first_name = target_user.get("first_name") or ""
                if username:
                    name_str = f"for @{username} ({target_user_id}) "
                elif first_name:
                    name_str = f"for {first_name} ({target_user_id}) "
        text = (
            "⌈ 📦 ᴏʀᴅᴇʀs ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            f"No orders are available {name_str}in this account."
        )
        back_btn = "emperor:orders" if is_emperor_context else "close"
        back_label = "⌈ 🔙 ʙᴀᴄᴋ ⌋" if is_emperor_context else BTN_CLOSE
        markup = InlineKeyboardMarkup([[InlineKeyboardButton(back_label, callback_data=back_btn)]])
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

    name_header = ""
    if target_user_id is not None:
        from armada.database.users import get_user
        target_user = await get_user(target_user_id)
        name_str = f"User: {target_user_id}"
        if target_user:
            username = target_user.get("username") or ""
            first_name = target_user.get("first_name") or ""
            if username:
                name_str = f"@{username} ({target_user_id})"
            elif first_name:
                name_str = f"{first_name} ({target_user_id})"
        name_header = f"👤 <b>{escape(name_str)}</b>\n"

    # Format message text
    text = (
        "⌈ 📦 ᴏʀᴅᴇʀs ⌋\n"
        f"{name_header}"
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
        cb_data = f"orders:view:{o_id}:{page}"
        if target_user_id is not None:
            cb_data += f":{target_user_id}"
        row.append(InlineKeyboardButton(f"⌈ #{o_id} ⌋", callback_data=cb_data))
        if len(row) == 2:
            keyboard_buttons.append(row)
            row = []
    if row:
        keyboard_buttons.append(row)

    # Add navigation buttons row
    nav_row = []
    if page > 1:
        cb_prev = f"orders:list:{page - 1}"
        if target_user_id is not None:
            cb_prev += f":{target_user_id}"
        nav_row.append(InlineKeyboardButton(BTN_PREV, callback_data=cb_prev))
    if page < total_pages:
        cb_next = f"orders:list:{page + 1}"
        if target_user_id is not None:
            cb_next += f":{target_user_id}"
        nav_row.append(InlineKeyboardButton(BTN_NEXT, callback_data=cb_next))
    if nav_row:
        keyboard_buttons.append(nav_row)

    # Add close or back button
    if is_emperor_context:
        keyboard_buttons.append([InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ⌋", callback_data="emperor:orders")])
    else:
        keyboard_buttons.append([InlineKeyboardButton(BTN_CLOSE, callback_data="close")])
    markup = InlineKeyboardMarkup(keyboard_buttons)
    
    return text, markup


# =========================
# Helper: Render Order Details Screen
# =========================
async def _render_order_details(user_id: int, order_id: str, page: int, target_user_id: int | None = None) -> tuple[str, InlineKeyboardMarkup]:
    # Fetch order record
    order = await orders_collection.find_one({"order_id": str(order_id)})
    
    # Security check: Must exist and belong to the requesting user, unless requesting user is Emperor
    from armada.utils.auth import is_emperor
    is_emp = await is_emperor(user_id)
    order_owner = int(order.get("user_id", 0)) if order else 0
    if not order or (order_owner != int(user_id) and not is_emp):
        text = (
            "⌈ 🚫 ɴᴏᴛ ғᴏᴜɴᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "The requested order could not be located."
        )
        back_cb = f"orders:list:{page}"
        if target_user_id is not None:
            back_cb += f":{target_user_id}"
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(BTN_BACK, callback_data=back_cb)],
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

    name_header = ""
    if target_user_id is not None:
        from armada.database.users import get_user
        target_user = await get_user(target_user_id)
        name_str = f"User: {target_user_id}"
        if target_user:
            username = target_user.get("username") or ""
            first_name = target_user.get("first_name") or ""
            if username:
                name_str = f"@{username} ({target_user_id})"
            elif first_name:
                name_str = f"{first_name} ({target_user_id})"
        name_header = f"👤 <b>{escape(name_str)}</b>\n"

    # Format Details Page Header
    text_lines = [
        "⌈ 📦 ᴏʀᴅᴇʀ ᴅᴇᴛᴀɪʟs ⌋\n" + (f"{name_header}\n" if name_header else "\n"),
        "<b>📦 Order Details</b>\n",
        f"ID : <code>{escape(str(order_id))}</code>\n",
        f"Asset : {asset_display}  Qty : <b>{order.get('quantity', 0):,}</b>\n",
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
    refresh_cb = f"orders:refresh:{order_id}:{page}"
    back_cb = f"orders:list:{page}"
    if target_user_id is not None:
        refresh_cb += f":{target_user_id}"
        back_cb += f":{target_user_id}"

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(BTN_REFRESH, callback_data=refresh_cb),
            InlineKeyboardButton(BTN_BACK, callback_data=back_cb)
        ],
        [InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ ⌋" if target_user_id is not None else BTN_CLOSE, callback_data="emperor:orders" if target_user_id is not None else "close")]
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
    img_name = "orders.png" if total_orders == 0 else "choose_order.png"
    photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", img_name)
    await safe_reply_photo(message, photo_path, caption=text, reply_markup=markup)


# =========================
# Callback Handlers
# =========================
@bot.on_callback_query(filters.regex(r"^orders:list:(\d+)(?::(\d+))?$"))
async def orders_list_callback(client, callback_query):
    user = getattr(callback_query, "from_user", None)
    if not user:
        return

    page = int(callback_query.matches[0].group(1))

    target_user_id = None
    is_emperor_context = False
    if len(callback_query.matches[0].groups()) > 1 and callback_query.matches[0].group(2):
        from armada.utils.auth import is_emperor
        target_user_id = int(callback_query.matches[0].group(2))
        is_emperor_context = True
        if not await is_emperor(user.id):
            await callback_query.answer("🚫 Emperor access required.", show_alert=True)
            return

    query_user_id = target_user_id if target_user_id is not None else user.id
    user_query = {"$or": [{"user_id": query_user_id}, {"user_id": str(query_user_id)}]}
    total_orders = await orders_collection.count_documents(user_query)

    text, markup = await _render_orders_page(user.id, page=page, target_user_id=target_user_id, is_emperor_context=is_emperor_context)
    
    import os
    img_name = "orders.png" if total_orders == 0 else "choose_order.png"
    photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", img_name)
    await safe_edit_message_media(callback_query.message, photo_path, caption=text, reply_markup=markup)
    await callback_query.answer()


@bot.on_callback_query(filters.regex(r"^orders:view:([\w-]+):(\d+)(?::(\d+))?$"))
async def orders_view_callback(client, callback_query):
    user = getattr(callback_query, "from_user", None)
    if not user:
        return

    order_id = callback_query.matches[0].group(1)
    page = int(callback_query.matches[0].group(2))

    target_user_id = None
    if len(callback_query.matches[0].groups()) > 2 and callback_query.matches[0].group(3):
        from armada.utils.auth import is_emperor
        target_user_id = int(callback_query.matches[0].group(3))
        if not await is_emperor(user.id):
            await callback_query.answer("🚫 Emperor access required.", show_alert=True)
            return
    
    text, markup = await _render_order_details(user.id, order_id, page=page, target_user_id=target_user_id)
    
    order = await orders_collection.find_one({"order_id": str(order_id)})
    status = str(order.get("status") if order else "").lower()
    import os
    if status in ["failed", "canceled", "cancelled"]:
        photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_failed+refunded.png")
    else:
        photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_processing_created.png")
        
    await safe_edit_message_media(callback_query.message, photo_path, caption=text, reply_markup=markup)
    await callback_query.answer()


@bot.on_callback_query(filters.regex(r"^orders:refresh:([\w-]+):(\d+)(?::(\d+))?$"))
async def orders_refresh_callback(client, callback_query):
    user = getattr(callback_query, "from_user", None)
    if not user:
        return

    order_id = callback_query.matches[0].group(1)
    page = int(callback_query.matches[0].group(2))

    target_user_id = None
    if len(callback_query.matches[0].groups()) > 2 and callback_query.matches[0].group(3):
        from armada.utils.auth import is_emperor
        target_user_id = int(callback_query.matches[0].group(3))
        if not await is_emperor(user.id):
            await callback_query.answer("🚫 Emperor access required.", show_alert=True)
            return
    
    text, markup = await _render_order_details(user.id, order_id, page=page, target_user_id=target_user_id)
    
    order = await orders_collection.find_one({"order_id": str(order_id)})
    status = str(order.get("status") if order else "").lower()
    import os
    if status in ["failed", "canceled", "cancelled"]:
        photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_failed+refunded.png")
    else:
        photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_processing_created.png")
        
    await safe_edit_message_media(callback_query.message, photo_path, caption=text, reply_markup=markup)
    await callback_query.answer("🔄 Order details reloaded.")
