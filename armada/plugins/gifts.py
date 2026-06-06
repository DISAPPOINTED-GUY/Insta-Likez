import random
import string
import logging
from datetime import datetime, timedelta, timezone
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.enums import ParseMode

from armada.__init__ import (
    bot,
    filters,
    logger,
    users_collection,
    async_user_state_collection,
    gift_logs_collection,
    giveaway_keys_collection,
    MAX_GIVEAWAY_HEARTS,
    MAX_GIVEAWAY_EYES
)
from armada.database.users import get_user
from armada.utils.auth import is_emperor
from armada.utils.access_gate import enforce_access
from armada.utils.message_safe import safe_reply_photo

# Generate secure random key (ARMADA-XXXX-XXXX)
def generate_giveaway_key() -> str:
    chars = string.ascii_uppercase + string.digits
    p1 = "".join(random.choices(chars, k=4))
    p2 = "".join(random.choices(chars, k=4))
    return f"ARMADA-{p1}-{p2}"

# Loop to verify key uniqueness in database
async def generate_unique_giveaway_key() -> str:
    while True:
        key = generate_giveaway_key()
        exists = await giveaway_keys_collection.find_one({"key": key}, {"_id": 1})
        if not exists:
            return key



# ── Emperor Dashboard Entry ──────────────────────────────────────────────────
@bot.on_callback_query(filters.regex(r"^emperor:gifts$"))
async def emperor_gifts_menu(client, callback_query):
    logger.info("[GIFT] emperor_gifts_menu callback user=%s", callback_query.from_user.id if callback_query.from_user else None)
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, callback_query.message.chat.id, 0.4)
    await callback_query.answer()

    text = (
        "⌈ 🎁 ɢɪғᴛs ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>Select Distribution Method.</b>"
    )

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ⌋", callback_data="gift:targeted:start"),
            InlineKeyboardButton("⌈ 🎉 ɢɪᴠᴇᴀᴡᴀʏ ⌋", callback_data="gift:giveaway:start")
        ],
        [
            InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="close")
        ]
    ])

    await callback_query.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
    await callback_query.answer()


@bot.on_message(filters.private & filters.command(["gift", "gifts"]))
async def gift_command_handler(client, message):
    if not await enforce_access(client, message):
        return

    user = getattr(message, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await message.reply("🚫 Emperor access required.")
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, message.chat.id)

    text = (
        "⌈ 🎁 ɢɪғᴛs ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>Select Distribution Method.</b>"
    )

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⌈ 🎯 ᴛᴀʀɢᴇᴛᴇ─ ⌋", callback_data="gift:targeted:start"),
            InlineKeyboardButton("⌈ 🎉 ɢɪᴠᴇᴀᴡᴀʏ ⌋", callback_data="gift:giveaway:start")
        ],
        [
            InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="close")
        ]
    ])

    # Fix button text to match exact style: ⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ⌋
    markup.inline_keyboard[0][0].text = "⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ⌋"

    import os
    photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "redeem_key.png")
    await safe_reply_photo(message, photo_path, caption=text, parse_mode=ParseMode.HTML, reply_markup=markup)

# ── Targeted Gifting: Start ──────────────────────────────────────────────────
@bot.on_callback_query(filters.regex(r"^gift:targeted:start$"))
async def gift_targeted_start(client, callback_query):
    logger.info("[GIFT] gift_targeted_start callback user=%s", callback_query.from_user.id if callback_query.from_user else None)
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, callback_query.message.chat.id, 0.4)
    user_id = int(user.id)
    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "user_id": user_id,
                "mode": "gifts_targeted_userid",
                "updated_at": datetime.now(timezone.utc)
            }
        },
        upsert=True
    )

    text = (
        "⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>Recipient Selection</b>\n\n"
        "Please enter the target User ID."
    )
    await callback_query.message.edit_text(text, parse_mode=ParseMode.HTML)
    await callback_query.answer()

# ── Giveaway: Start ──────────────────────────────────────────────────────────
@bot.on_callback_query(filters.regex(r"^gift:giveaway:start$"))
async def gift_giveaway_start(client, callback_query):
    logger.info("[GIFT] gift_giveaway_start callback user=%s", callback_query.from_user.id if callback_query.from_user else None)
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, callback_query.message.chat.id, 0.4)
    user_id = int(user.id)
    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "user_id": user_id,
                "mode": "gifts_giveaway_asset_selection",
                "updated_at": datetime.now(timezone.utc)
            }
        },
        upsert=True
    )

    text = (
        "⌈ 🎉 ɢɪᴠᴇᴀᴡᴀʏ ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>Asset Selection</b>\n\n"
        "Select the asset type for the giveaway."
    )

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⌈ ❤️ ʟɪᴋᴇs ⌋", callback_data="gift:giveaway:asset:likes"),
            InlineKeyboardButton("⌈ 👀 ᴠɪᴇᴡs ⌋", callback_data="gift:giveaway:asset:views")
        ],
        [
            InlineKeyboardButton("⌈ ❤️ + 👀 ʙᴏᴛʜ ⌋", callback_data="gift:giveaway:asset:both")
        ],
        [
            InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="gift:giveaway:cancel")
        ]
    ])

    await callback_query.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
    await callback_query.answer()

# ── Intercept Emperor Gift Wizard Messages ───────────────────────────────────
@bot.on_message(filters.private & filters.text & ~filters.regex(r"^/"), group=-3)
async def emperor_gift_wizard_handler(client, message):
    user = getattr(message, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        message.continue_propagation()
        return
    user_id = int(user.id)

    state_doc = await async_user_state_collection.find_one({"user_id": user_id})
    if not state_doc:
        message.continue_propagation()
        return

    mode = state_doc.get("mode", "")
    if not mode.startswith("gifts_"):
        message.continue_propagation()
        return

    # Inactivity check (30 minutes)
    updated_at = state_doc.get("updated_at")
    if updated_at:
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - updated_at).total_seconds() > 1800:
            await async_user_state_collection.delete_one({"user_id": user_id})
            text = (
                "⌈ 🚫 sᴇssɪᴏɴ ᴇxᴘɪʀᴇᴅ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                "Session expired due to inactivity.\n\n"
                "Please try again."
            )
            await message.reply(text, parse_mode=ParseMode.HTML)
            return

    if mode == "gifts_targeted_userid":
        await handle_targeted_recipient(client, message, state_doc)
    elif mode == "gifts_targeted_amount":
        await handle_targeted_amount(client, message, state_doc)
    elif mode == "gifts_targeted_hearts_amount":
        await handle_targeted_hearts_amount(client, message, state_doc)
    elif mode == "gifts_targeted_eyes_amount":
        await handle_targeted_eyes_amount(client, message, state_doc)
    elif mode == "gifts_giveaway_amount":
        await handle_giveaway_amount(client, message, state_doc)
    elif mode == "gifts_giveaway_hearts_amount":
        await handle_giveaway_hearts_amount(client, message, state_doc)
    elif mode == "gifts_giveaway_eyes_amount":
        await handle_giveaway_eyes_amount(client, message, state_doc)

async def handle_gift_invalid_attempt(client, message, state_doc) -> bool:
    user_id = state_doc["user_id"]
    attempts = state_doc.get("invalid_attempts", 0) + 1
    if attempts > 3:
        await async_user_state_collection.delete_one({"user_id": user_id})
        text = (
            "⌈ 🚫 ᴛᴏᴏ ᴍᴀɴʏ ᴀᴛᴛᴇᴍᴘᴛs ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "You have entered an invalid parameter more than 3 times.\n"
            "Please try again using the <b>/gift</b> command or Emperor Panel."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return True
    else:
        await async_user_state_collection.update_one(
            {"user_id": user_id},
            {"$set": {"invalid_attempts": attempts, "updated_at": datetime.now(timezone.utc)}}
        )
        return False

# ── Targeted Distribution: Recipient ID ──────────────────────────────────────
async def handle_targeted_recipient(client, message, state_doc):
    import re
    user_id = state_doc["user_id"]
    raw_id = message.text.strip()

    recipient_doc = None
    recipient_id = None

    if raw_id.isdigit():
        recipient_id = int(raw_id)
        recipient_doc = await get_user(recipient_id)
    else:
        username_clean = raw_id.lstrip("@").strip()
        if username_clean:
            recipient_doc = await users_collection.find_one({
                "username": {"$regex": f"^{re.escape(username_clean)}$", "$options": "i"}
            })
            if recipient_doc:
                recipient_id = recipient_doc.get("user_id")

    if not recipient_doc:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɴᴏᴛ ғᴏᴜɴᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Recipient not found in database. Please enter a valid registered User ID or Username."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "gift_recipient": recipient_id,
                "mode": "gifts_targeted_asset_selection",
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    text = (
        "⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>Asset Selection</b>\n\n"
        f"Recipient ID  <code>{recipient_id}</code>\n\n"
        "Select the asset type to distribute."
    )

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⌈ ❤️ ʟɪᴋᴇs ⌋", callback_data="gift:targeted:asset:likes"),
            InlineKeyboardButton("⌈ 👀 ᴠɪᴇᴡs ⌋", callback_data="gift:targeted:asset:views")
        ],
        [
            InlineKeyboardButton("⌈ ❤️ + 👀 ʙᴏᴛʜ ⌋", callback_data="gift:targeted:asset:both")
        ],
        [
            InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="gift:targeted:cancel")
        ]
    ])

    await message.reply(text, parse_mode=ParseMode.HTML, reply_markup=markup)

# ── Targeted Gifting Asset Selection Callbacks ────────────────────────────────
@bot.on_callback_query(filters.regex(r"^gift:targeted:asset:(likes|views|both)$"))
async def gift_targeted_asset_callback(client, callback_query):
    logger.info("[GIFT] gift_targeted_asset_callback callback user=%s data=%s", callback_query.from_user.id if callback_query.from_user else None, callback_query.data)
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    user_id = int(user.id)
    state_doc = await async_user_state_collection.find_one({"user_id": user_id})
    if not state_doc or state_doc.get("mode") != "gifts_targeted_asset_selection":
        await callback_query.answer("⚠️ Session expired.", show_alert=True)
        return

    asset = callback_query.data.split(":")[-1]

    if asset == "both":
        await async_user_state_collection.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "gift_asset": "both",
                    "mode": "gifts_targeted_hearts_amount",
                    "updated_at": datetime.now(timezone.utc)
                }
            }
        )
        text = (
            "⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "<b>Quantity Selection</b>\n\n"
            "Please enter the Likes amount to distribute."
        )
    else:
        await async_user_state_collection.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "gift_asset": asset,
                    "mode": "gifts_targeted_amount",
                    "updated_at": datetime.now(timezone.utc)
                }
            }
        )
        label = "Likes" if asset == "likes" else "Views"
        text = (
            "⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "<b>Quantity Selection</b>\n\n"
            f"Please enter the amount of {label} to distribute."
        )

    await callback_query.message.edit_text(text, parse_mode=ParseMode.HTML)
    await callback_query.answer()

# ── Targeted Gifting: Single Asset Amount ────────────────────────────────────
async def handle_targeted_amount(client, message, state_doc):
    user_id = state_doc["user_id"]
    asset = state_doc["gift_asset"]
    recipient = state_doc["gift_recipient"]
    raw_amount = message.text.strip()

    if not raw_amount.isdigit():
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Amount must be a positive whole number."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    amount = int(raw_amount)
    if amount <= 0:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Amount must be greater than zero."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    cap = MAX_GIVEAWAY_HEARTS if asset == "likes" else MAX_GIVEAWAY_EYES
    if amount > cap:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            f"Quantity exceeds maximum configured cap of {cap:,}."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "gift_hearts_amount": amount if asset == "likes" else 0,
                "gift_eyes_amount": amount if asset == "views" else 0,
                "mode": "confirming_targeted_gift",
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    type_label = "❤️ Likes" if asset == "likes" else "👀 Views"
    await show_targeted_confirmation(message, recipient, type_label, f"<b>{amount:,}</b>")

# ── Targeted Gifting: Hearts Amount (Both) ───────────────────────────────────
async def handle_targeted_hearts_amount(client, message, state_doc):
    user_id = state_doc["user_id"]
    raw_amount = message.text.strip()

    if not raw_amount.isdigit():
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Likes amount must be a positive whole number."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    amount = int(raw_amount)
    if amount <= 0:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Amount must be greater than zero."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    if amount > MAX_GIVEAWAY_HEARTS:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            f"Likes exceeds maximum configured cap of {MAX_GIVEAWAY_HEARTS:,}."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "gift_hearts_amount": amount,
                "mode": "gifts_targeted_eyes_amount",
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    text = (
        "⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>Quantity Selection</b>\n\n"
        "Please enter the Views amount to distribute."
    )
    await message.reply(text, parse_mode=ParseMode.HTML)

# ── Targeted Gifting: Eyes Amount (Both) ─────────────────────────────────────
async def handle_targeted_eyes_amount(client, message, state_doc):
    user_id = state_doc["user_id"]
    recipient = state_doc["gift_recipient"]
    raw_amount = message.text.strip()

    if not raw_amount.isdigit():
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Views amount must be a positive whole number."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    amount = int(raw_amount)
    if amount <= 0:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Amount must be greater than zero."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    if amount > MAX_GIVEAWAY_EYES:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            f"Views exceeds maximum configured cap of {MAX_GIVEAWAY_EYES:,}."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "gift_eyes_amount": amount,
                "mode": "confirming_targeted_gift",
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    hearts_qty = state_doc["gift_hearts_amount"]
    await show_targeted_confirmation(message, recipient, "❤️ Likes + 👀 Views", f"Likes : <b>{hearts_qty:,}</b>\nViews : <b>{amount:,}</b>")

async def show_targeted_confirmation(message, recipient, type_label, amt_label):
    text = (
        "⌈ 🎁 ᴄᴏɴғɪʀᴍ ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>🎯 Targeted Distribution</b>\n\n"
        f"Recipient : <code>{recipient}</code>\n"
        f"Asset : {type_label}\n"
        f"Amount : {amt_label}\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "Confirm distribution details."
    )

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⌈ ✅ ᴄᴏɴғɪʀᴍ ⌋", callback_data="gift:targeted:confirm"),
            InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="gift:targeted:cancel")
        ]
    ])

    await message.reply(text, parse_mode=ParseMode.HTML, reply_markup=markup)

# ── Targeted Distribution: Confirm / Cancel Callbacks ────────────────────────
@bot.on_callback_query(filters.regex(r"^gift:targeted:confirm$"))
async def gift_targeted_confirm(client, callback_query):
    logger.info("[GIFT] gift_targeted_confirm callback user=%s", callback_query.from_user.id if callback_query.from_user else None)
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, callback_query.message.chat.id, 0.4)
    user_id = int(user.id)
    state_doc = await async_user_state_collection.find_one({"user_id": user_id})
    if not state_doc or state_doc.get("mode") != "confirming_targeted_gift":
        await callback_query.answer("⚠️ Session expired.", show_alert=True)
        return

    # Confirm Targeted Gift
    recipient_id = state_doc["gift_recipient"]
    asset = state_doc["gift_asset"]
    hearts_amount = state_doc.get("gift_hearts_amount", 0)
    eyes_amount = state_doc.get("gift_eyes_amount", 0)

    # Recheck recipient exists
    recipient_doc = await get_user(recipient_id)
    if not recipient_doc:
        await callback_query.answer("⚠️ Recipient no longer exists in DB.", show_alert=True)
        await async_user_state_collection.delete_one({"user_id": user_id})
        return

    # Increment balance atomically
    inc_query = {}
    if hearts_amount > 0:
        inc_query["hearts"] = hearts_amount
        inc_query["likes"] = hearts_amount
        inc_query["balance"] = hearts_amount
    if eyes_amount > 0:
        inc_query["eyes"] = eyes_amount

    await users_collection.update_one(
        {"$or": [{"user_id": recipient_id}, {"_id": recipient_id}]},
        {"$inc": inc_query}
    )

    from armada.database.system import increment_distributed_stats
    await increment_distributed_stats(hearts_amount, eyes_amount)

    # Check and trigger tier upgrade on reaching withdrawal milestone
    from armada.database.referrals import check_and_trigger_tier_upgrade
    await check_and_trigger_tier_upgrade(client, recipient_id)

    # Create audit record
    now = datetime.now(timezone.utc)
    log_doc = {
        "type": "targeted_gift",
        "actor": user_id,
        "recipient": recipient_id,
        "asset": asset,
        "hearts": hearts_amount,
        "eyes": eyes_amount,
        "timestamp": now
    }
    await gift_logs_collection.insert_one(log_doc)

    # Notify recipient
    notify_parts = []
    if hearts_amount > 0:
        notify_parts.append(f"❤️ Likes : <b>+{hearts_amount:,}</b>")
    if eyes_amount > 0:
        notify_parts.append(f"👀 Views : <b>+{eyes_amount:,}</b>")

    notify_text = (
        "⌈ 🎁 ʀᴇᴄᴇɪᴠᴇᴅ ⌋\n\n"
        "<b>🎁 Reward Received</b>\n\n"
        + "\n".join(notify_parts)
    )

    try:
        await client.send_message(recipient_id, notify_text, parse_mode=ParseMode.HTML)
    except Exception:
        logger.warning("Could not notify targeted recipient user_id=%d", recipient_id)

    # Clear state and edit message
    await async_user_state_collection.delete_one({"user_id": user_id})

    text = (
        "⌈ 🎁 ɢɪғᴛ sᴇɴᴛ ⌋\n\n"
        "<b>✅ Distribution Completed</b>\n"
        f"Recipient : <code>{recipient_id}</code>"
    )
    await callback_query.message.edit_text(text, parse_mode=ParseMode.HTML)
    await callback_query.answer("Gift distributed successfully!")


@bot.on_callback_query(filters.regex(r"^gift:targeted:cancel$"))
async def gift_targeted_cancel(client, callback_query):
    logger.info("[GIFT] gift_targeted_cancel callback user=%s", callback_query.from_user.id if callback_query.from_user else None)
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, callback_query.message.chat.id, 0.4)
    user_id = int(user.id)
    await async_user_state_collection.delete_one({"user_id": user_id})
    try:
        await callback_query.message.delete()
    except Exception:
        pass
    await callback_query.answer("Distribution cancelled.")

# ── Giveaway: Asset Selection Callbacks ──────────────────────────────────────
@bot.on_callback_query(filters.regex(r"^gift:giveaway:asset:(likes|views|both)$"))
async def gift_giveaway_asset_callback(client, callback_query):
    logger.info("[GIFT] gift_giveaway_asset_callback callback user=%s data=%s", callback_query.from_user.id if callback_query.from_user else None, callback_query.data)
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, callback_query.message.chat.id, 0.4)
    user_id = int(user.id)
    state_doc = await async_user_state_collection.find_one({"user_id": user_id})
    if not state_doc or state_doc.get("mode") != "gifts_giveaway_asset_selection":
        await callback_query.answer("⚠️ Session expired.", show_alert=True)
        return

    asset = callback_query.data.split(":")[-1]

    if asset == "both":
        await async_user_state_collection.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "gift_asset": "both",
                    "mode": "gifts_giveaway_hearts_amount",
                    "updated_at": datetime.now(timezone.utc)
                }
            }
        )
        text = (
            "⌈ 🎉 ɢɪᴠᴇᴀᴡᴀʏ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "<b>Quantity Selection</b>\n\n"
            "Please enter the giveaway Likes amount."
        )
    else:
        await async_user_state_collection.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "gift_asset": asset,
                    "mode": "gifts_giveaway_amount",
                    "updated_at": datetime.now(timezone.utc)
                }
            }
        )
        label = "Likes" if asset == "likes" else "Views"
        text = (
            "⌈ 🎉 ɢɪᴠᴇᴀᴡᴀʏ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "<b>Quantity Selection</b>\n\n"
            f"Please enter the giveaway {label} amount."
        )

    await callback_query.message.edit_text(text, parse_mode=ParseMode.HTML)
    await callback_query.answer()

# ── Giveaway: Single Asset Amount ────────────────────────────────────────────
async def handle_giveaway_amount(client, message, state_doc):
    user_id = state_doc["user_id"]
    asset = state_doc["gift_asset"]
    raw_amount = message.text.strip()

    if not raw_amount.isdigit():
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Amount must be a positive whole number."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    amount = int(raw_amount)
    if amount <= 0:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Amount must be greater than zero."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    cap = MAX_GIVEAWAY_HEARTS if asset == "likes" else MAX_GIVEAWAY_EYES
    if amount > cap:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            f"Quantity exceeds maximum configured cap of {cap:,}."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "gift_hearts_amount": amount if asset == "likes" else 0,
                "gift_eyes_amount": amount if asset == "views" else 0,
                "mode": "confirming_giveaway",
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    type_label = "❤️ Likes" if asset == "likes" else "👀 Views"
    await show_giveaway_confirmation(message, type_label, f"<b>{amount:,}</b>")

# ── Giveaway: Hearts Amount (Both) ───────────────────────────────────────────
async def handle_giveaway_hearts_amount(client, message, state_doc):
    user_id = state_doc["user_id"]
    raw_amount = message.text.strip()

    if not raw_amount.isdigit():
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Likes amount must be a positive whole number."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    amount = int(raw_amount)
    if amount <= 0:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Amount must be greater than zero."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    if amount > MAX_GIVEAWAY_HEARTS:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            f"Likes exceeds maximum configured cap of {MAX_GIVEAWAY_HEARTS:,}."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "gift_hearts_amount": amount,
                "mode": "gifts_giveaway_eyes_amount",
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    text = (
        "⌈ 🎉 ɢɪᴠᴇᴀᴡᴀʏ ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>Quantity Selection</b>\n\n"
        "Please enter the giveaway Views amount."
    )
    await message.reply(text, parse_mode=ParseMode.HTML)

# ── Giveaway: Eyes Amount (Both) ─────────────────────────────────────────────
async def handle_giveaway_eyes_amount(client, message, state_doc):
    user_id = state_doc["user_id"]
    raw_amount = message.text.strip()

    if not raw_amount.isdigit():
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Views amount must be a positive whole number."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    amount = int(raw_amount)
    if amount <= 0:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "Amount must be greater than zero."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    if amount > MAX_GIVEAWAY_EYES:
        if await handle_gift_invalid_attempt(client, message, state_doc):
            return
        text = (
            "⌈ 🚫 ʟɪᴍɪᴛ ʀᴇsᴛʀɪᴄᴛᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            f"Views exceeds maximum configured cap of {MAX_GIVEAWAY_EYES:,}."
        )
        await message.reply(text, parse_mode=ParseMode.HTML)
        return

    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "gift_eyes_amount": amount,
                "mode": "confirming_giveaway",
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    hearts_qty = state_doc["gift_hearts_amount"]
    await show_giveaway_confirmation(message, "❤️ Likes + 👀 Views", f"Likes : <b>{hearts_qty:,}</b>\nViews : <b>{amount:,}</b>")

async def show_giveaway_confirmation(message, type_label, amt_label):
    text = (
        "⌈ 🎁 ᴄᴏɴғɪʀᴍ ⌋\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>🎉 Giveaway Creation</b>\n\n"
        f"Asset : {type_label}\n"
        f"Amount : {amt_label}\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "Confirm giveaway creation."
    )

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⌈ ✅ ᴄᴏɴғɪʀᴍ ⌋", callback_data="gift:giveaway:confirm"),
            InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="gift:giveaway:cancel")
        ]
    ])

    await message.reply(text, parse_mode=ParseMode.HTML, reply_markup=markup)

# ── Giveaway: Confirm / Cancel Callbacks ──────────────────────────────────────
@bot.on_callback_query(filters.regex(r"^gift:giveaway:confirm$"))
async def gift_giveaway_confirm(client, callback_query):
    logger.info("[GIFT] gift_giveaway_confirm callback user=%s", callback_query.from_user.id if callback_query.from_user else None)
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, callback_query.message.chat.id, 0.4)
    user_id = int(user.id)
    state_doc = await async_user_state_collection.find_one({"user_id": user_id})
    if not state_doc or state_doc.get("mode") != "confirming_giveaway":
        await callback_query.answer("⚠️ Session expired.", show_alert=True)
        return

    # Confirm Giveaway -> Key Generation (Collision Checked Loop)
    hearts_qty = state_doc["gift_hearts_amount"]
    eyes_qty = state_doc["gift_eyes_amount"]

    unique_key = await generate_unique_giveaway_key()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=7)

    # Store key document
    key_doc = {
        "key": unique_key,
        "hearts": hearts_qty,
        "eyes": eyes_qty,
        "redeemed": False,
        "created_by": user_id,
        "created_at": now,
        "expires_at": expires_at,
        "redeemed_by": None,
        "redeemed_at": None,
        "redeem_ip": None
    }
    await giveaway_keys_collection.insert_one(key_doc)

    # Log creation
    log_doc = {
        "type": "giveaway_creation",
        "actor": user_id,
        "key": unique_key,
        "hearts": hearts_qty,
        "eyes": eyes_qty,
        "timestamp": now
    }
    await gift_logs_collection.insert_one(log_doc)

    # Clear state
    await async_user_state_collection.delete_one({"user_id": user_id})

    text = (
        "⌈ 🎉 ɢɪᴠᴇᴀᴡᴀʏ ⌋\n\n"
        "<b>✅ Distribution Key Created</b>\n"
        f"❤️ Likes : <b>{hearts_qty:,}</b>  👀 Views : <b>{eyes_qty:,}</b>\n\n"
        "━━━━━━━━━━━━━━\n\n"
        "<b>Key</b>\n"
        f"<code>{unique_key}</code>"
    )

    await callback_query.message.edit_text(text, parse_mode=ParseMode.HTML)
    await callback_query.answer("Giveaway key created successfully!")


@bot.on_callback_query(filters.regex(r"^gift:giveaway:cancel$"))
async def gift_giveaway_cancel(client, callback_query):
    logger.info("[GIFT] gift_giveaway_cancel callback user=%s", callback_query.from_user.id if callback_query.from_user else None)
    if not await enforce_access(client, callback_query):
        return

    user = getattr(callback_query, "from_user", None)
    if not user or not await is_emperor(int(user.id)):
        await callback_query.answer("🚫 Emperor access required.", show_alert=True)
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, callback_query.message.chat.id, 0.4)
    user_id = int(user.id)
    await async_user_state_collection.delete_one({"user_id": user_id})
    try:
        await callback_query.message.delete()
    except Exception:
        pass
    await callback_query.answer("Giveaway cancelled.")

# ── User Interface: Redeem Button ────────────────────────────────────────────
@bot.on_message(filters.private & (filters.regex(r"^⌈ 🎁 ʀᴇᴅᴇᴇᴍ ⌋$") | filters.command("redeem")))
async def user_redeem_entry(client, message):
    if not await enforce_access(client, message):
        return

    user = getattr(message, "from_user", None)
    if not user:
        return

    from armada.utils.ui_transition import pulse_ui
    await pulse_ui(client, message.chat.id)
    user_id = int(user.id)

    # Set redeem mode
    await async_user_state_collection.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "user_id": user_id,
                "mode": "awaiting_redeem_key",
                "updated_at": datetime.now(timezone.utc)
            }
        },
        upsert=True
    )

    text = (
        "⌈ 🎁 ʀᴇᴅᴇᴇᴍ ⌋\n\n"
        "<b>🔑 Redeem Distribution Key</b>\n"
        "<i>Paste your reward or giveaway code below.</i>"
    )
    import os
    photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "redeem_key.png")
    await safe_reply_photo(message, photo_path, caption=text)

# ── Intercept User Redeem Key ────────────────────────────────────────────────
@bot.on_message(filters.private & filters.text & ~filters.regex(r"^/"), group=-4)
async def user_redeem_key_interceptor(client, message):
    user = getattr(message, "from_user", None)
    if not user:
        message.continue_propagation()
        return
    user_id = int(user.id)

    state_doc = await async_user_state_collection.find_one({"user_id": user_id})
    if not state_doc or state_doc.get("mode") != "awaiting_redeem_key":
        message.continue_propagation()
        return

    # Inactivity check (30 minutes)
    updated_at = state_doc.get("updated_at")
    if updated_at:
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - updated_at).total_seconds() > 1800:
            await async_user_state_collection.delete_one({"user_id": user_id})
            text = (
                "⌈ ⏳ sᴇssɪᴏɴ ᴇxᴘɪʀᴇᴅ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                "Redeem session expired due to inactivity.\n\n"
                "Please try again."
            )
            import os
            photo_path_failed = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_failed+refunded.png")
            await safe_reply_photo(message, photo_path_failed, caption=text)
            return

    key_input = message.text.strip().upper()

    # Look up key
    key_doc = await giveaway_keys_collection.find_one({"key": key_input})
    if not key_doc:
        text = (
            "⌈ 🚫 ɪɴᴠᴀʟɪᴅ ᴋᴇʏ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "The entered distribution key is invalid or does not exist."
        )
        import os
        photo_path_failed = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_failed+refunded.png")
        await safe_reply_photo(message, photo_path_failed, caption=text)
        await async_user_state_collection.delete_one({"user_id": user_id})
        return

    # Expiration check
    expires_at = key_doc.get("expires_at")
    if expires_at:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > expires_at:
            text = (
                "⌈ 🚫 ᴋᴇʏ ᴇxᴘɪʀᴇᴅ ⌋\n\n"
                "━━━━━━━━━━━━━━\n\n"
                "This distribution key has expired."
            )
            import os
            photo_path_failed = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_failed+refunded.png")
            await safe_reply_photo(message, photo_path_failed, caption=text)
            await async_user_state_collection.delete_one({"user_id": user_id})
            return

    # Redemption check
    if key_doc.get("redeemed", False):
        text = (
            "⌈ 🚫 ᴀʟʀᴇᴀᴅʏ ʀᴇᴅᴇᴇᴍᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "This distribution key has already been redeemed."
        )
        import os
        photo_path_failed = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_failed+refunded.png")
        await safe_reply_photo(message, photo_path_failed, caption=text)
        await async_user_state_collection.delete_one({"user_id": user_id})
        return

    # Atomically update key status to prevent race conditions / double spends
    result = await giveaway_keys_collection.update_one(
        {
            "key": key_input,
            "redeemed": False,
            "expires_at": {"$gt": datetime.now(timezone.utc)}
        },
        {
            "$set": {
                "redeemed": True,
                "redeemed_by": user_id,
                "redeemed_at": datetime.now(timezone.utc),
                "redeem_ip": None
            }
        }
    )

    if getattr(result, "modified_count", 0) == 0:
        text = (
            "⌈ 🚫 ᴀʟʀᴇᴀᴅʏ ʀᴇᴅᴇᴇᴍᴇᴅ ⌋\n\n"
            "━━━━━━━━━━━━━━\n\n"
            "This distribution key has already been redeemed or expired."
        )
        import os
        photo_path_failed = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "order_failed+refunded.png")
        await safe_reply_photo(message, photo_path_failed, caption=text)
        await async_user_state_collection.delete_one({"user_id": user_id})
        return

    # Credit user balances atomically (with legacy support)
    hearts_reward = int(key_doc.get("hearts", 0) or 0)
    eyes_reward = int(key_doc.get("eyes", 0) or 0)

    inc_query = {}
    if hearts_reward > 0:
        inc_query["hearts"] = hearts_reward
        inc_query["likes"] = hearts_reward
        inc_query["balance"] = hearts_reward
    if eyes_reward > 0:
        inc_query["eyes"] = eyes_reward

    await users_collection.update_one(
        {"$or": [{"user_id": user_id}, {"_id": user_id}]},
        {"$inc": inc_query}
    )

    from armada.database.system import increment_distributed_stats
    await increment_distributed_stats(hearts_reward, eyes_reward)

    # Check and trigger tier upgrade on reaching withdrawal milestone
    from armada.database.referrals import check_and_trigger_tier_upgrade
    await check_and_trigger_tier_upgrade(client, user_id)

    # Log redemption audit record
    now = datetime.now(timezone.utc)
    log_doc = {
        "type": "giveaway_redemption",
        "actor": user_id,
        "key": key_input,
        "hearts": hearts_reward,
        "eyes": eyes_reward,
        "timestamp": now
    }
    await gift_logs_collection.insert_one(log_doc)

    # Clear state
    await async_user_state_collection.delete_one({"user_id": user_id})

    # Render results
    notify_parts = []
    if hearts_reward > 0:
        notify_parts.append(f"❤️ Likes : <b>+{hearts_reward:,}</b>")
    if eyes_reward > 0:
        notify_parts.append(f"👀 Views : <b>+{eyes_reward:,}</b>")

    text = (
        "⌈ 🎁 ʀᴇᴅᴇᴇᴍᴇᴅ ⌋\n\n"
        "<b>✅ Rewards Added</b>\n\n"
        + "\n".join(notify_parts)
    )
    import os
    photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "daily_bonus.png")
    await safe_reply_photo(message, photo_path, caption=text)
