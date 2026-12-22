import asyncio
import logging
import time
from datetime import datetime, timezone

from pyrogram.enums import ParseMode
from armada.__init__ import orders_collection, logger, EMPERORS
from armada.utils.panel_client import PanelClient

# Status mapping to standardize values to the exact required set:
# Pending, Processing, Partial, Completed, Canceled, Failed, VerificationRequired
STATUS_MAP = {
    "Pending": "Pending",
    "Processing": "Processing",
    "Inprogress": "Processing",
    "In Progress": "Processing",
    "Partial": "Partial",
    "Completed": "Completed",
    "Canceled": "Canceled",
    "Cancelled": "Canceled",
    "Failed": "Failed"
}

_sync_task = None
_last_balance_alert_time = 0

async def start_background_sync(bot):
    """
    Launches the background order status synchronization loop.
    Guarantees a singleton worker task across reloads/reconnections.
    """
    global _sync_task
    if _sync_task is not None and not _sync_task.done():
        logger.info("Background order sync task is already running (singleton).")
        return
    
    _sync_task = asyncio.create_task(run_periodic_sync(bot))
    logger.info("Background order sync task started successfully.")

async def run_periodic_sync(bot):
    logger.info("Background order status sync worker loop running...")
    while True:
        try:
            await check_panel_balance(bot)
        except Exception:
            logger.exception("Error occurred during background panel balance check")
        try:
            await check_active_orders(bot)
        except Exception:
            logger.exception("Error occurred during background order status sync")
        await asyncio.sleep(60)

async def check_panel_balance(bot):
    global _last_balance_alert_time
    now_time = time.time()
    if now_time - _last_balance_alert_time < 3600:
        return

    client = PanelClient()
    try:
        balance_res = await client.balance()
    except Exception:
        logger.exception("Failed to fetch balance for periodic low-balance warning")
        return

    if isinstance(balance_res, dict) and "error" not in balance_res and "http_error" not in balance_res:
        from armada.__init__ import USD_TO_INR_RATE
        currency = str(balance_res.get("currency", "$") or "$").strip()
        balance_val = balance_res.get("balance", "0.00")
        display_currency = "₹"
        try:
            val_float = float(balance_val)
            if currency.upper() == "USD" or currency == "$":
                balance_inr = val_float * USD_TO_INR_RATE
            elif currency.upper() == "INR" or currency == "₹":
                balance_inr = val_float
            else:
                # Non-USD/INR currency: display raw balance/currency and avoid false INR conversion
                balance_inr = val_float
                display_currency = f"{currency} "
        except (ValueError, TypeError):
            balance_inr = 0.0

        if display_currency == "₹" and balance_inr < 5.0 or (display_currency != "₹" and balance_inr < 0.1):
            text = (
                "⚠️ <b>Low Panel Balance Alert</b>\n\n"
                "━━━━━━━━━━━━━━\n\n"
                f"💰 Panel Balance : <b>{display_currency}{balance_inr:.2f}</b>\n\n"
                "⚠️ <i>Please refill the SMM panel balance immediately!</i>"
            )
            for emp_id in EMPERORS:
                try:
                    await bot.send_message(emp_id, text, parse_mode=ParseMode.HTML)
                except Exception:
                    logger.exception("Failed to send low balance alert to emperor: %s", emp_id)
            _last_balance_alert_time = now_time

async def check_active_orders(bot):
    # Poll orders that are Pending, Processing, or VerificationRequired
    active_orders = await orders_collection.find({
        "status": {"$in": ["Pending", "Processing", "VerificationRequired"]}
    }).to_list(None)

    if not active_orders:
        return

    now = datetime.now(timezone.utc)
    to_exclude = set()
    for order in active_orders:
        created_at = order.get("created_at")
        if not created_at:
            continue
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        
        age_seconds = (now - created_at).total_seconds()
        if age_seconds > 28800: # 8 hours
            order_type = order.get("type", "")
            quantity = int(order.get("quantity", 0) or 0)
            is_large = False
            if order_type == "likes" and quantity >= 200:
                is_large = True
            elif order_type == "views" and quantity >= 2500:
                is_large = True
            
            if not is_large:
                oid = order.get("order_id")
                logger.info("Order %s has been syncing for >8 hours and is not large. Marking as Failed.", oid)
                await orders_collection.update_one(
                    {"order_id": oid},
                    {
                        "$set": {
                            "status": "Failed",
                            "updated_at": now,
                        },
                        "$push": {
                            "status_history": {"status": "Failed", "time": now, "reason": "Sync timeout (>8 hours)"}
                        }
                    }
                )
                to_exclude.add(oid)

    # Only poll order IDs that are valid digits (meaning they have been placed on SMM panel)
    valid_orders = [o for o in active_orders if str(o.get("order_id", "")).isdigit() and o.get("order_id") not in to_exclude]
    if not valid_orders:
        return

    client = PanelClient()
    order_ids = [str(o["order_id"]) for o in valid_orders]
    
    logger.info("Syncing SMM statuses for %d orders...", len(order_ids))
    
    # Try multiStatus first
    res = None
    try:
        res = await client.multiStatus(order_ids)
    except Exception:
        logger.warning("multiStatus API call failed. Falling back to individual status checks.")

    now = datetime.now(timezone.utc)

    if isinstance(res, dict) and "error" not in res:
        # Success via multiStatus
        for oid, details in res.items():
            if isinstance(details, dict) and "status" in details:
                await update_order_status(bot, oid, details, now)
    else:
        # Fallback to individual status checks
        for order in valid_orders:
            oid = str(order["order_id"])
            try:
                details = await client.status(oid)
                if isinstance(details, dict) and "status" in details and "error" not in details:
                    await update_order_status(bot, oid, details, now)
            except Exception:
                logger.warning("Failed to check status for individual order: %s", oid)

async def update_order_status(bot, order_id: str, details: dict, now: datetime):
    raw_status = details.get("status", "").strip().title()
    new_status = STATUS_MAP.get(raw_status, raw_status)
    
    # Get current order status from DB
    order = await orders_collection.find_one({"order_id": order_id})
    if not order:
        return

    current_status = order.get("status")
    if current_status != new_status:
        logger.info("Order %s status changed: %s -> %s", order_id, current_status, new_status)
        await orders_collection.update_one(
            {"order_id": order_id},
            {
                "$set": {
                    "status": new_status,
                    "updated_at": now,
                    "charge": details.get("charge"),
                    "remains": details.get("remains"),
                    "start_count": details.get("start_count"),
                },
                "$push": {
                    "status_history": {"status": new_status, "time": now}
                }
            }
        )

        if new_status == "Completed":
            user_id = order.get("user_id")
            if user_id:
                try:
                    user_id = int(user_id)
                    try:
                        user = await bot.get_users(user_id)
                    except Exception:
                        class MockUser:
                            def __init__(self, uid):
                                self.id = uid
                                self.username = None
                                self.first_name = "User"
                                self.last_name = None
                        user = MockUser(user_id)

                    from html import escape
                    from armada.utils.formatters import _format_ist_datetime
                    from armada.plugins.withdraw import send_proof_log
                    
                    created_at = order.get("created_at") or now
                    time_str = _format_ist_datetime(created_at)

                    # 1. Send details to user private chat
                    def _get_status_display(s: str) -> str:
                        s = str(s or "").strip()
                        if s == "Pending":
                            return "🟡 Pending"
                        elif s in ("VerificationRequired", "Verification Required"):
                            return "🟡 Verification Required"
                        elif s == "Processing":
                            return "🔵 Processing"
                        elif s == "Completed":
                            return "🟢 Completed"
                        elif s == "Failed":
                            return "🔴 Failed"
                        else:
                            return f"⚪ {s}" if s else "⚪ Unknown"

                    status_display = _get_status_display("Completed")
                    first_name = str(getattr(user, "first_name", "") or "").strip()
                    last_name = str(getattr(user, "last_name", "") or "").strip()
                    full_name = " ".join(part for part in (first_name, last_name) if part) or f"User {user.id}"
                    username = getattr(user, "username", None)
                    username_line = f"@{escape(username)}" if username else f"<a href='tg://user?id={user.id}'>{escape(full_name)}</a>"
                    
                    withdraw_type = order.get("type")
                    type_label = "Likes" if withdraw_type == "likes" else "Views"
                    type_icon = "❤️" if withdraw_type == "likes" else "👀"
                    type_line = f"{type_icon} {type_label} : <b>{order.get('quantity', 0):,}</b>"
                    
                    user_text = (
                        "⌈ 🎉 ᴏʀᴅᴇʀ ᴄᴏᴍᴘʟᴇᴛᴇᴅ ⌋\n\n"
                        "━━━━━━━━━━━━━━\n\n"
                        "👤 <b>User</b>\n\n"
                        f"{username_line}\n\n"
                        "━━━━━━━━━━━━━━\n\n"
                        "📦 <b>Order Details</b>\n\n"
                        f"{type_line}\n\n"
                        f"🆔 Order ID : <code>{escape(str(order_id))}</code>\n\n"
                        f"📊 Status : <b>{status_display}</b>\n\n"
                        "━━━━━━━━━━━━━━\n\n"
                        "🔗 <b>Target Link</b>\n\n"
                        f"<code>{escape(str(order.get('link') or ''))}</code>\n\n"
                        "━━━━━━━━━━━━━━\n\n"
                        "🕒 <b>Created</b>\n\n"
                        f"{escape(str(time_str or ''))}"
                    )
                    try:
                        await bot.send_message(user_id, user_text, parse_mode=ParseMode.HTML)
                        logger.info("Notified user %s of completed order %s", user_id, order_id)
                    except Exception:
                        logger.exception("Failed to send completion message to user %s", user_id)
                    
                    # 2. Post to Proofs channel
                    try:
                        await send_proof_log(
                            bot,
                            user,
                            withdraw_type,
                            order.get("quantity", 0),
                            order.get("link"),
                            order_id,
                            "Completed",
                            time_str
                        )
                        logger.info("Posted completion proof to channel for order %s", order_id)
                    except Exception:
                        logger.exception("Failed to post completion proof to channel for order %s", order_id)

                except Exception:
                    logger.exception("Failed to build/send completion notifications for order %s", order_id)
