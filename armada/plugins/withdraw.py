import time
import re
import logging
import os
from html import escape
from datetime import datetime, timezone
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, InputMediaPhoto
from pyrogram.enums import ParseMode

from armada.__init__ import (
    bot,
    filters,
    logger,
    users_collection,
    async_user_state_collection,
    orders_collection,
    WITHDRAWALS_ENABLED
)
from armada.database.users import get_user
from armada.utils.force_sub import check_force_sub, send_force_sub_prompt
from armada.utils.access_gate import enforce_access
from armada.utils.panel_client import PanelClient
from armada.utils.formatters import _format_ist_datetime
from armada.utils.message_safe import safe_reply_photo, safe_edit_message_media, safe_edit_caption, safe_send_photo

_IMAGES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images")
_PROCESSING_PHOTO = os.path.join(_IMAGES_DIR, "choose_order.png")
_FAILED_PHOTO = os.path.join(_IMAGES_DIR, "order_failed+refunded.png")
_SUCCESS_PHOTO = os.path.join(_IMAGES_DIR, "order_created.png")

# Instagram Post / Reel / TV / Share URL Validation Regex
URL_REGEX = re.compile(
    r'^https?://(?:(?:www|m)\.)?instagram\.com/'
    r'(?:(?:[A-Za-z0-9_.]+/)?(?:p|reel|reels|tv)/[A-Za-z0-9_-]+'
    r'|share/(?:(?:p|reel)/)?[A-Za-z0-9_-]+)'
    r'/?(?:\?[^\s]*)?$',
    re.IGNORECASE,
)

def is_valid_url(url: str) -> bool:
    return bool(URL_REGEX.match((url or "").strip()))


def round_to_nearest_50(q: int) -> int:
    remainder = q % 50
    base = (q // 50) * 50
    if remainder >= 26:
        return base + 50
    else:
        return base

# Service limit cache variables
_services_cache = None
_services_cache_time = 0

async def get_service_limit(service_id: int) -> tuple[int, int]:
    global _services_cache, _services_cache_time
    now = time.time()
    
    # Try refreshing if 10 mins have passed
    if not _services_cache or now - _services_cache_time > 600:
        try:
            panel = PanelClient()
            res = await panel.services()
            if isinstance(res, list):
                _services_cache = {int(s["service"]): s for s in res if "service" in s}
                _services_cache_time = now
            elif isinstance(res, dict) and "error" not in res:
                _services_cache = {int(k): v for k, v in res.items()}
                _services_cache_time = now
            logger.info("Successfully refreshed SMM panel service limits cache.")
        except Exception:
            logger.exception("Failed to refresh service limits cache. Using stale cache.")

    min_val, max_val = None, None
    if _services_cache and service_id in _services_cache:
        s_data = _services_cache[service_id]
        try:
            min_val = int(s_data.get("min"))
        except (TypeError, ValueError):
            pass
        try:
            max_val = int(s_data.get("max"))
        except (TypeError, ValueError):
            pass

    # Default fallbacks if not found or cache failed
    if min_val is None:
        min_val = 50 if service_id == int(os.getenv("LIKES_SERVICE_ID", 0)) else 500
    if max_val is None:
        max_val = 100000

    return min_val, max_val


# ── Callback Handler: Asset Choice ───────────────────────────────────────────
@bot.on_callback_query(filters.regex(r"^withdraw:(likes|views)$"))
async def withdraw_asset_callback(client, callback_query):
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user:
        await callback_query.answer()
        return
    user_id = int(user.id)

    if not WITHDRAWALS_ENABLED:
        await callback_query.answer("⚠️ Withdrawals are temporarily disabled.", show_alert=True)
        return

    # Check eligibility again
    user_doc = await get_user(user_id)
    hearts = int((user_doc or {}).get("hearts", 0) or 0)
    eyes = int((user_doc or {}).get("eyes", 0) or 0)
    
    has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
    
    # Check if user is a daily bonus farmer (claims > 0, referrals < 3) and this is a subsequent withdrawal
    total_bonus_claims = int((user_doc or {}).get("total_bonus_claims", 0) or 0)
    total_referrals = int((user_doc or {}).get("total_referrals", (user_doc or {}).get("referrals", 0)) or 0)
    if has_withdrawn and total_bonus_claims > 0 and total_referrals < 3:
        await callback_query.answer("⚠️ Withdrawal Blocked: Subsequent withdrawals for daily bonus farmers require a minimum of 3 referrals.", show_alert=True)
        return

    req_hearts = 100 if has_withdrawn else 50
    req_eyes = 1000 if has_withdrawn else 500

    withdraw_type = callback_query.data.split(":")[-1]
    
    if withdraw_type == "likes":
        if hearts < req_hearts:
            await callback_query.answer("⚠️ You do not meet the minimum balance for Likes.", show_alert=True)
            return
        label = "Likes"
        emoji = "❤️"
    else:
        if eyes < req_eyes:
            await callback_query.answer("⚠️ You do not meet the minimum balance for Views.", show_alert=True)
            return
        label = "Views"
        emoji = "👀"

    # Save initial wizard state
    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "user_id": user_id,
                "mode": "awaiting_withdraw_link",
                "withdraw_type": withdraw_type,
                "updated_at": datetime.now(timezone.utc)
            }
        },
        upsert=True
    )

    text = (
        "⌈ 💸 ᴏʀᴅᴇʀ sᴇᴛᴜᴘ ⌋\n\n"
        "<b>🎯 Link Target</b>\n"
        "<i>Paste your Instagram post link below.</i>"
    )
    await callback_query.message.edit_media(
        media=InputMediaPhoto(_PROCESSING_PHOTO, caption=text, parse_mode=ParseMode.HTML)
    )
    await callback_query.answer()

# ── Intercept State Messages ──────────────────────────────────────────────────
@bot.on_message(filters.private & filters.text & ~filters.regex(r"^/"), group=-2)
async def withdraw_state_handler(client, message):
    user = getattr(message, "from_user", None)
    if not user:
        message.continue_propagation()
        return
    user_id = int(user.id)

    state_doc = await async_user_state_collection.find_one({"user_id": user_id})
    if not state_doc:
        message.continue_propagation()
        return

    mode = state_doc.get("mode")
    if mode not in ["awaiting_withdraw_link", "awaiting_withdraw_quantity"]:
        message.continue_propagation()
        return

    # Inactivity check (30 minutes)
    updated_at = state_doc.get("updated_at")
    if updated_at:
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        if (now - updated_at).total_seconds() > 1800:
            await async_user_state_collection.delete_one({"user_id": user_id})
            text = (
                "⌈ 🚫 sᴇssɪᴏɴ ᴇxᴘɪʀᴇᴅ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                "Withdrawal session expired due to inactivity.\n\n"
                "Please try again."
            )
            await safe_reply_photo(message, _FAILED_PHOTO, caption=text, parse_mode=ParseMode.HTML)
            return

    if mode == "awaiting_withdraw_link":
        await handle_withdraw_link(client, message, state_doc)
    elif mode == "awaiting_withdraw_quantity":
        await handle_withdraw_quantity(client, message, state_doc)

async def handle_withdraw_invalid_attempt(client, message, state_doc) -> bool:
    user_id = state_doc["user_id"]
    attempts = state_doc.get("invalid_attempts", 0) + 1
    if attempts > 3:
        await async_user_state_collection.delete_one({"user_id": user_id})
        text = (
            "⌈ 🚫 ᴛᴏᴏ ᴍᴀɴʏ ᴀᴛᴛᴇᴍᴘᴛs ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "You have entered an invalid input more than 3 times.\n"
            "Please try again using the <b>Withdraw</b> button."
        )
        await safe_reply_photo(message, _FAILED_PHOTO, caption=text, parse_mode=ParseMode.HTML)
        return True
    else:
        await async_user_state_collection.update_one(
            {"user_id": user_id},
            {"$set": {"invalid_attempts": attempts, "updated_at": datetime.now(timezone.utc)}}
        )
        return False

# ── Wizard Step 2: Handle Link ────────────────────────────────────────────────
async def handle_withdraw_link(client, message, state_doc):
    user_id = state_doc["user_id"]
    link = message.text.strip()

    if not is_valid_url(link):
        if await handle_withdraw_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ʟɪɴᴋ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "The link you provided is not a valid Instagram post or reel URL.\n"
            "Please try again with a valid link."
        )
        await safe_reply_photo(message, _FAILED_PHOTO, caption=text, parse_mode=ParseMode.HTML)
        return

    # Save link and transition to quantity state
    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "withdraw_link": link,
                "mode": "awaiting_withdraw_quantity",
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    user_doc = await get_user(user_id)
    withdraw_type = state_doc.get("withdraw_type")
    
    if withdraw_type == "likes":
        balance = int((user_doc or {}).get("hearts", 0) or 0)
        label = "Likes"
        emoji = "❤️"
    else:
        balance = int((user_doc or {}).get("eyes", 0) or 0)
        label = "Views"
        emoji = "👀"

    text = (
        "⌈ 💸 ᴏʀᴅᴇʀ sᴇᴛᴜᴘ ⌋\n\n"
        "<b>📈 Quantity Selection</b>\n"
        f"{emoji} Available {label} : <b>{balance:,}</b>\n\n"
        "<i>Enter the quantity to withdraw.</i>"
    )
    await safe_reply_photo(message, _PROCESSING_PHOTO, caption=text, parse_mode=ParseMode.HTML)

# ── Wizard Step 3: Handle Quantity ────────────────────────────────────────────
async def handle_withdraw_quantity(client, message, state_doc):
    user_id = state_doc["user_id"]
    withdraw_type = state_doc["withdraw_type"]
    raw_qty = message.text.strip()

    if not raw_qty.isdigit():
        if await handle_withdraw_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Quantity must be a positive whole number."
        )
        await safe_reply_photo(message, _FAILED_PHOTO, caption=text, parse_mode=ParseMode.HTML)
        return

    original_quantity = int(raw_qty)
    quantity = round_to_nearest_50(original_quantity)

    if quantity <= 0:
        if await handle_withdraw_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Quantity must be greater than zero."
        )
        await safe_reply_photo(message, _FAILED_PHOTO, caption=text, parse_mode=ParseMode.HTML)
        return

    user_doc = await get_user(user_id)
    balance_key = "hearts" if withdraw_type == "likes" else "eyes"
    balance = int((user_doc or {}).get(balance_key, 0) or 0)

    if quantity > balance:
        if await handle_withdraw_invalid_attempt(client, message, state_doc):
            return
        if quantity != original_quantity:
            text = (
                "⌈ 🚫 ɪɴsᴜғғɪᴄɪᴇɴᴛ ʙᴀʟᴀɴᴄᴇ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                f"Your request of {original_quantity:,} was adjusted to {quantity:,} (multiple of 50).\n"
                f"This exceeds your available balance of {balance:,}."
            )
        else:
            text = (
                "⌈ 🚫 ɪɴsᴜғғɪᴄɪᴇɴᴛ ʙᴀʟᴀɴᴄᴇ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                f"The requested quantity exceeds your available balance of {balance}."
            )
        await safe_reply_photo(message, _FAILED_PHOTO, caption=text, parse_mode=ParseMode.HTML)
        return

    # Check Tier requirements
    has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
    if withdraw_type == "likes":
        tier_min = 100 if has_withdrawn else 50
        service_id = int(os.getenv("LIKES_SERVICE_ID", 0))
    else:
        tier_min = 1000 if has_withdrawn else 500
        service_id = int(os.getenv("VIEWS_SERVICE_ID", 0))

    # Fetch panel service limits (handles availability gracefully)
    smm_min, smm_max = await get_service_limit(service_id)
    min_allowed = max(tier_min, smm_min)

    if quantity < min_allowed:
        if await handle_withdraw_invalid_attempt(client, message, state_doc):
            return
        if quantity != original_quantity:
            text = (
                "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                f"Your request of {original_quantity:,} was adjusted to {quantity:,} (multiple of 50).\n"
                f"This is below the minimum required amount of {min_allowed}."
            )
        else:
            text = (
                "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                f"Quantity is below the minimum required amount of {min_allowed}."
            )
        await safe_reply_photo(message, _FAILED_PHOTO, caption=text, parse_mode=ParseMode.HTML)
        return

    if quantity > smm_max:
        if await handle_withdraw_invalid_attempt(client, message, state_doc):
            return
        if quantity != original_quantity:
            text = (
                "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                f"Your request of {original_quantity:,} was adjusted to {quantity:,} (multiple of 50).\n"
                f"This exceeds the maximum service limit of {smm_max}."
            )
        else:
            text = (
                "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                f"Quantity exceeds the maximum service limit of {smm_max}."
            )
        await safe_reply_photo(message, _FAILED_PHOTO, caption=text, parse_mode=ParseMode.HTML)
        return

    # Save quantity and transition to confirming state
    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "withdraw_quantity": quantity,
                "original_quantity": original_quantity,
                "mode": "confirming_withdraw",
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    type_label = "❤️ Likes" if withdraw_type == "likes" else "👀 Views"
    link = state_doc["withdraw_link"]

    review_lines = [
        "⌈ 💸 ʀᴇᴠɪᴇᴡ ᴏʀᴅᴇʀ ⌋\n\n",
        "<b>📦 Order Details</b>\n",
        f"{type_label} : <b>{quantity:,}</b>\n\n"
    ]
    if quantity != original_quantity:
        review_lines.append(
            f"⚠️ <b>Adjusted from :</b> <code>{original_quantity:,}</code>\n"
            "💡 <b>Reason :</b> Rounded to nearest multiple of 50\n\n"
        )
    review_lines.extend([
        "━━━━━━━━━━━━━━\n\n",
        "<b>🎯 Target</b>\n",
        f"<code>{escape(link)}</code>\n\n",
        "━━━━━━━━━━━━━━\n\n",
        "<i>Review before confirming.</i>"
    ])
    text = "".join(review_lines)

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⌈ ✅ ᴄᴏɴғɪʀᴍ ⌋", callback_data="withdraw:confirm"),
            InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="withdraw:cancel")
        ]
    ])

    await safe_reply_photo(message, _PROCESSING_PHOTO, caption=text, parse_mode=ParseMode.HTML, reply_markup=markup)

# ── Callback Handlers: Confirm / Cancel ───────────────────────────────────────
@bot.on_callback_query(filters.regex(r"^withdraw:(confirm|cancel)$"))
async def withdraw_confirm_cancel_callback(client, callback_query):
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user:
        await callback_query.answer()
        return
    user_id = int(user.id)

    state_doc = await async_user_state_collection.find_one({"user_id": user_id})
    if not state_doc or state_doc.get("mode") != "confirming_withdraw":
        await callback_query.answer("⚠️ Session expired. Please start over.", show_alert=True)
        return

    # Atomic state claim prevents double-tap race conditions on both confirm and cancel
    action = callback_query.data.split(":")[-1]

    if action == "cancel":
        claimed_cancel = await async_user_state_collection.find_one_and_delete(
            {"user_id": user_id, "mode": "confirming_withdraw"}
        )
        if not claimed_cancel:
            await callback_query.answer("⚠️ Session expired. Please start over.", show_alert=True)
            return
        try:
            await callback_query.message.delete()
        except Exception:
            pass

        text = (
            "⌈ 💸 ᴏʀᴅᴇʀ sᴇᴛᴜᴘ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Order cancelled."
        )
        await safe_send_photo(client, user_id, photo=_FAILED_PHOTO, caption=text, parse_mode=ParseMode.HTML)
        await callback_query.answer("Order cancelled.")
        return

    state_doc = await async_user_state_collection.find_one_and_update(
        {"user_id": user_id, "mode": "confirming_withdraw"},
        {"$set": {"mode": "processing_withdraw", "updated_at": datetime.now(timezone.utc)}},
    )
    if not state_doc:
        await callback_query.answer("⚠️ Order is already processing or session expired.", show_alert=True)
        return

    # Action is confirm: Place order
    withdraw_type = state_doc["withdraw_type"]
    quantity = state_doc["withdraw_quantity"]
    link = state_doc["withdraw_link"]
    original_quantity = state_doc.get("original_quantity", quantity)

    # Recheck balance, tier and force-sub
    user_doc = await get_user(user_id)
    balance_key = "hearts" if withdraw_type == "likes" else "eyes"
    balance = int((user_doc or {}).get(balance_key, 0) or 0)
    has_withdrawn = bool((user_doc or {}).get("has_withdrawn", False) or (user_doc or {}).get("first_withdrawal_done", False))
    
    # Check if user is a daily bonus farmer (claims > 0, referrals < 3) and this is a subsequent withdrawal
    total_bonus_claims = int((user_doc or {}).get("total_bonus_claims", 0) or 0)
    total_referrals = int((user_doc or {}).get("total_referrals", (user_doc or {}).get("referrals", 0)) or 0)
    if has_withdrawn and total_bonus_claims > 0 and total_referrals < 3:
        await callback_query.answer("⚠️ Withdrawal Blocked: Subsequent withdrawals for daily bonus farmers require a minimum of 3 referrals.", show_alert=True)
        await async_user_state_collection.delete_one({"user_id": user_id})
        return

    tier_min = (100 if has_withdrawn else 50) if withdraw_type == "likes" else (1000 if has_withdrawn else 500)

    # 1. Force sub check (restore confirming state so the user can retry after verifying)
    if not await check_force_sub(client, user_id):
        await async_user_state_collection.update_one(
            {"user_id": user_id, "mode": "processing_withdraw"},
            {"$set": {"mode": "confirming_withdraw", "updated_at": datetime.now(timezone.utc)}},
        )
        await send_force_sub_prompt(client, callback_query)
        return

    # 2. Tier minimum check
    if quantity < tier_min:
        await async_user_state_collection.delete_one({"user_id": user_id})
        await callback_query.answer("⚠️ You no longer meet eligibility requirements.", show_alert=True)
        return

    # 3. Atomic Deduction
    inc_query = {balance_key: -quantity}
    if withdraw_type == "likes":
        inc_query["balance"] = -quantity
        inc_query["likes"] = -quantity

    deduct_result = await users_collection.update_one(
        {
            "$or": [{"user_id": user_id}, {"_id": user_id}],
            balance_key: {"$gte": quantity}
        },
        {
            "$inc": inc_query,
            "$set": {
                "last_active": datetime.now(timezone.utc)
            }
        }
    )

    if getattr(deduct_result, "modified_count", 0) == 0:
        await callback_query.answer("⚠️ Insufficient balance. Order aborted.", show_alert=True)
        await async_user_state_collection.delete_one({"user_id": user_id})
        return

    # Place SMM panel order
    service_id = int(os.getenv("LIKES_SERVICE_ID" if withdraw_type == "likes" else "VIEWS_SERVICE_ID", 0))
    panel = PanelClient()

    logger.info("Placing SMM order for user_id=%d type=%s service_id=%d qty=%d", user_id, withdraw_type, service_id, quantity)
    
    order_id = None
    explicit_error = None
    is_unknown_failure = False

    try:
        response = await panel.order(service_id, link, quantity)
        if isinstance(response, dict):
            if "order" in response:
                order_id = str(response["order"])
            elif "error" in response:
                explicit_error = str(response["error"])
            elif "http_error" in response:
                is_unknown_failure = True
                logger.error("HTTP error during SMM panel order: %s", response)
            else:
                is_unknown_failure = True
                logger.error("Invalid response fields from SMM panel order: %s", response)
        else:
            is_unknown_failure = True
            logger.error("Non-dictionary response from SMM panel order: %s", response)
    except Exception:
        is_unknown_failure = True
        logger.exception("Exception occurred while communicating with SMM panel")

    now = datetime.now(timezone.utc)
    time_str = _format_ist_datetime(now)

    # Clear state in all ending branches
    await async_user_state_collection.delete_one({"user_id": user_id})

    # Branch on SMM outcome
    if order_id:
        # CASE 1: Success
        # Upgrade user tier and increment withdrawal stats
        await users_collection.update_one(
            {"$or": [{"user_id": user_id}, {"_id": user_id}]},
            {
                "$inc": {"withdrawals": 1},
                "$set": {
                    "has_withdrawn": True,
                    "first_withdrawal_done": True
                }
            }
        )

        # Store order record
        order_doc = {
            "order_id": order_id,
            "user_id": user_id,
            "type": withdraw_type,
            "quantity": quantity,
            "link": link,
            "status": "Pending",
            "service_id": service_id,
            "created_at": now,
            "updated_at": now,
            "status_history": [
                {"status": "Pending", "time": now}
            ]
        }
        if quantity != original_quantity:
            order_doc["original_quantity"] = original_quantity
            order_doc["adjusted"] = True
            order_doc["adjustment_reason"] = "Nearest multiple of 50"
        await orders_collection.insert_one(order_doc)

        type_icon = "❤️" if withdraw_type == "likes" else "👀"
        type_label = "Likes" if withdraw_type == "likes" else "Views"
        
        success_text_lines = [
            "<b>⌈ 💸 ᴏʀᴅᴇʀ sᴜʙᴍɪᴛᴛᴇᴅ ⌋</b>\n\n",
            "<b>━━━━━━━━━━━━━━</b>\n\n",
            "<b>🚀 Order Confirmed</b>\n\n",
            f"<b>Your {type_label} order has been successfully placed and queued for delivery.</b>\n\n",
            "<b>━━━━━━━━━━━━━━</b>\n\n",
            f"<b>{type_icon} {type_label} : {quantity:,}</b>\n\n"
        ]
        if quantity != original_quantity:
            success_text_lines.append(
                f"<b>⚠️ Adjusted from : <code>{original_quantity:,}</code></b>\n"
                f"<b>💡 Reason : Rounded to nearest multiple of 50</b>\n\n"
                "<b>━━━━━━━━━━━━━━</b>\n\n"
            )
        success_text_lines.extend([
            f"<b>🆔 Order ID : <code>{escape(order_id)}</code></b>\n\n",
            "<b>━━━━━━━━━━━━━━</b>\n\n",
            "<b>🔔 We'll notify you automatically when delivery is complete.</b>\n\n",
            "<b>━━━━━━━━━━━━━━</b>\n\n",
            "<b>⏳ Delivery times may vary depending on provider availability.</b>"
        ])
        text = "".join(success_text_lines)
        
        from armada.utils.ui_labels import BTN_REFRESH, BTN_BACK, BTN_CLOSE
        markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(BTN_REFRESH, callback_data=f"orders:refresh:{order_id}:1"),
                InlineKeyboardButton(BTN_BACK, callback_data="orders:list:1")
            ],
            [
                InlineKeyboardButton(BTN_CLOSE, callback_data="close")
            ]
        ])
        
        await safe_edit_message_media(
            callback_query.message,
            photo=_SUCCESS_PHOTO,
            caption=text,
            parse_mode=ParseMode.HTML,
            reply_markup=markup
        )
        await callback_query.answer("Order successfully placed!")

        # Post to Proof log
        await send_proof_log(client, callback_query.from_user, withdraw_type, quantity, link, order_id, "Pending", time_str, original_quantity)

    elif explicit_error:
        # CASE 2: Explicit Rejection -> Atomic Refund
        refund_inc = {balance_key: quantity}
        if withdraw_type == "likes":
            refund_inc["balance"] = quantity
            refund_inc["likes"] = quantity

        await users_collection.update_one(
            {"$or": [{"user_id": user_id}, {"_id": user_id}]},
            {"$inc": refund_inc}
        )

        text = (
            "⌈ 💸 ᴏʀᴅᴇʀ ғᴀɪʟᴇᴅ ⌋\n\n"
            "<b>🚫 Order Rejected</b>\n"
            f"<i>{escape(explicit_error)}</i>\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "✅ Your balance has been <b>refunded</b>."
        )
        await safe_edit_message_media(
            callback_query.message,
            photo=_FAILED_PHOTO,
            caption=text,
            parse_mode=ParseMode.HTML
        )
        await callback_query.answer("Order rejected. Refunded.", show_alert=True)

    else:
        # CASE 3: Unknown / Network Failure -> No Refund, Set to VerificationRequired
        temp_order_id = f"unknown_{user_id}_{int(time.time())}"
        
        order_doc = {
            "order_id": temp_order_id,
            "user_id": user_id,
            "type": withdraw_type,
            "quantity": quantity,
            "link": link,
            "status": "VerificationRequired",
            "service_id": service_id,
            "created_at": now,
            "updated_at": now,
            "status_history": [
                {"status": "VerificationRequired", "time": now}
            ]
        }
        if quantity != original_quantity:
            order_doc["original_quantity"] = original_quantity
            order_doc["adjusted"] = True
            order_doc["adjustment_reason"] = "Nearest multiple of 50"
        await orders_collection.insert_one(order_doc)

        type_label = "❤️ Likes" if withdraw_type == "likes" else "👀 Views"
        held_text_lines = [
            "⌈ ⚠️ ʜᴇʟᴅ ғᴏʀ ʀᴇᴠɪᴇᴡ ⌋\n\n",
            "━━━━━━━━━━━━━━\n\n",
            "We were unable to verify your order status immediately due to a network delay.\n",
            "The transaction is being held for verification.\n\n",
            "━━━━━━━━━━━━━━\n\n",
            "<b>📦 Order Details</b>\n\n",
            f"Type : {type_label}\n",
            f"Quantity : <b>{quantity:,}</b>\n"
        ]
        if quantity != original_quantity:
            held_text_lines.append(
                f"Original Request : <b>{original_quantity:,}</b>\n"
                "Adjustment Reason : Nearest multiple of 50\n\n"
            )
        held_text_lines.extend([
            f"Link : <code>{escape(link)}</code>\n\n",
            "━━━━━━━━━━━━━━\n\n",
            "Status : <b>Verification Required</b>"
        ])
        text = "".join(held_text_lines)
        await safe_edit_caption(callback_query.message, text, parse_mode=ParseMode.HTML)
        await callback_query.answer("Order pending verification.", show_alert=True)

        # Post to Proof log
        await send_proof_log(client, callback_query.from_user, withdraw_type, quantity, link, temp_order_id, "VerificationRequired", time_str, original_quantity)

# ── Proof Channel Sender ──────────────────────────────────────────────────────
async def send_proof_log(client, user, withdraw_type, quantity, link, order_id, status, time_str, original_quantity=None):
    from armada.__init__ import PROOFS_CHANNEL_ID
    target = PROOFS_CHANNEL_ID
    
    if not target:
        from armada.plugins.start import _proofs_url
        url = _proofs_url()
        if url:
            if "t.me/" in url:
                username = url.split("t.me/")[-1].strip("/")
                if not username.startswith("+") and not username.startswith("joinchat/"):
                    target = f"@{username}"
    
    if target:
        try:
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
                    return f"⚪ {escape(s)}" if s else "⚪ Unknown"

            status_display = _get_status_display(status)
            
            first_name = str(getattr(user, "first_name", "") or "").strip()
            last_name = str(getattr(user, "last_name", "") or "").strip()
            full_name = " ".join(part for part in (first_name, last_name) if part) or f"User {user.id}"
            username = getattr(user, "username", None)
            username_line = f"@{escape(username)}" if username else f"<a href='tg://user?id={user.id}'>{escape(full_name)}</a>"
            
            type_label = "Likes" if withdraw_type == "likes" else "Views"
            type_icon = "❤️" if withdraw_type == "likes" else "👀"
            type_line = f"{type_icon} {type_label} : <b>{quantity:,}</b>"
            if original_quantity is not None and original_quantity != quantity:
                type_line += f"\n⚠️ Adjusted from : <b>{original_quantity:,}</b> (Nearest multiple of 50)"
            
            proof_text = (
                "⌈ 📸 ᴏʀᴅᴇʀ ʟᴏɢ ⌋\n\n"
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
                f"<code>{escape(str(link or ''))}</code>\n\n"
                "━━━━━━━━━━━━━━\n\n"
                "🕒 <b>Created</b>\n\n"
                f"{escape(str(time_str or ''))}"
            )
            await client.send_message(target, proof_text, parse_mode=ParseMode.HTML)
            logger.info("Proof log sent successfully to channel: %s", target)
        except Exception:
            logger.exception("Failed to send proof log message to channel: %s", target)
