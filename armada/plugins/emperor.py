from armada.__init__ import bot, filters, InlineKeyboardMarkup, InlineKeyboardButton, logger, async_user_state_collection
from armada.utils.auth import is_emperor
from armada.utils.ui_builder import build_channel_keyboard
from armada.utils.keyboards import get_emperor_dashboard_keyboard
from armada.database.forcesub_channels import get_force_sub_channels, remove_channel_by_id
from pyrogram.enums import ParseMode


async def store_emperor_state(user_id: int, state: str, chat_id: int | None = None, message_id: int | None = None):
	await async_user_state_collection.update_one(
		{"user_id": int(user_id)},
		{"$set": {"emperor_state": state, "emperor_chat_id": chat_id, "emperor_message_id": message_id}},
		upsert=True
	)


async def get_emperor_state(user_id: int) -> dict:
	doc = await async_user_state_collection.find_one({"user_id": int(user_id)})
	return doc or {}


async def clear_emperor_state(user_id: int):
	await async_user_state_collection.update_one(
		{"user_id": int(user_id)},
		{"$unset": {"emperor_state": "", "emperor_chat_id": "", "emperor_message_id": ""}}
	)



@bot.on_callback_query(filters.regex(r"^emperor:force_sub_main$"))
async def emperor_force_sub_main(client, query):
	user = getattr(query, "from_user", None)
	if not user or not await is_emperor(user.id):
		await query.answer("🚫 Emperor access required.", show_alert=True)
		return

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, query.message.chat.id, 0.4)
	await query.answer()
	channels = await get_force_sub_channels()
	
	text = (
		"⌈ 🛡️ ꜰᴏʀᴄᴇ ꜱᴜʙ ᴍᴀɴᴀɢᴇʀ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Manage required channels for force subscription.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		f"Total channels: {len(channels)}"
	)
	if any(c.get("source") == "env" for c in channels):
		text += "\n\n⚠️ Using Environment Fallback Channels"

	# Build keyboard with Add button
	markup = build_channel_keyboard(channels, "emperor:fs_manage")
	buttons = list(markup.inline_keyboard)
	
	# Insert Add Channel button before the close button
	buttons.insert(-1, [InlineKeyboardButton("⌈ ➕ ᴀᴅᴅ ᴄʜᴀɴɴᴇʟ ⌋", callback_data="emperor:fs_add")])
	# Insert Back button
	buttons.insert(-1, [InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ⌋", callback_data="emperor:dashboard")])
	
	markup = InlineKeyboardMarkup(buttons)
	
	await query.message.edit_text(text, reply_markup=markup)


@bot.on_callback_query(filters.regex(r"^emperor:dashboard$"))
async def emperor_dashboard_back(client, query):
	user = getattr(query, "from_user", None)
	if not user or not await is_emperor(user.id):
		await query.answer("🚫 Emperor access required.", show_alert=True)
		return

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, query.message.chat.id, 0.4)
	await query.answer()
	text = (
		"⌈ ⚙️ ᴇᴍᴘᴇʀᴏʀ ᴘᴀɴᴇʟ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Welcome to the management panel.\n"
		"Use the buttons below to manage bot configuration."
	)
	await query.message.edit_text(text, reply_markup=get_emperor_dashboard_keyboard())


@bot.on_callback_query(filters.regex(r"^emperor:fs_manage:(-?\d+)$"))
async def emperor_fs_manage_channel(client, query):
	user = getattr(query, "from_user", None)
	if not user or not await is_emperor(user.id):
		await query.answer("🚫 Emperor access required.", show_alert=True)
		return

	channel_id = int(query.matches[0].group(1))
	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, query.message.chat.id, 0.4)
	await query.answer()
	
	channels = await get_force_sub_channels()
	channel_info = next((c for c in channels if c.get("channel_id") == channel_id), None)
	
	if not channel_info:
		text = (
			"⌈ 🚫 ɴᴏᴛ ғᴏᴜɴᴅ ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"Channel not found."
		)
		await query.message.edit_text(text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ⌋", callback_data="emperor:force_sub_main")]]))
		return

	title = channel_info.get("title") or "Unknown"
	username = channel_info.get("username") or ""
	
	text = (
		"⌈ 🛠️ ᴍᴀɴᴀɢᴇ ᴄʜᴀɴɴᴇʟ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		f"Title : {title}\n"
		f"Username : @{username}\n"
		f"ID : {channel_id}\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Choose an action below."
	)
	
	markup = InlineKeyboardMarkup([
		[InlineKeyboardButton("⌈ 🗑️ ʀᴇᴍᴏᴠᴇ ⌋", callback_data=f"emperor:fs_remove:{channel_id}")],
		[InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ⌋", callback_data="emperor:force_sub_main")]
	])
	
	await query.message.edit_text(text, reply_markup=markup)


@bot.on_callback_query(filters.regex(r"^emperor:fs_remove:(-?\d+)$"))
async def emperor_fs_remove_channel(client, query):
	user = getattr(query, "from_user", None)
	if not user or not await is_emperor(user.id):
		await query.answer("🚫 Emperor access required.", show_alert=True)
		return

	channel_id = int(query.matches[0].group(1))
	await remove_channel_by_id(channel_id)
	
	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, query.message.chat.id, 0.4)
	await query.answer("✅ Channel removed.", show_alert=True)
	
	# Go back to main manager
	channels = await get_force_sub_channels()
	text = (
		"⌈ 🛡️ ꜰᴏʀᴄᴇ ꜱᴜʙ ᴍᴀɴᴀɢᴇʀ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Manage required channels for force subscription.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		f"Total channels: {len(channels)}"
	)
	if any(c.get("source") == "env" for c in channels):
		text += "\n\n⚠️ Using Environment Fallback Channels"
	markup = build_channel_keyboard(channels, "emperor:fs_manage")
	buttons = list(markup.inline_keyboard)
	buttons.insert(-1, [InlineKeyboardButton("⌈ ➕ ᴀᴅᴅ ᴄʜᴀɴɴᴇʟ ⌋", callback_data="emperor:fs_add")])
	buttons.insert(-1, [InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ⌋", callback_data="emperor:dashboard")])
	
	await query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(buttons))


@bot.on_callback_query(filters.regex(r"^emperor:fs_add$"))
async def emperor_fs_add_channel(client, query):
	user = getattr(query, "from_user", None)
	if not user or not await is_emperor(user.id):
		await query.answer("🚫 Emperor access required.", show_alert=True)
		return

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, query.message.chat.id, 0.4)
	await query.answer()
	
	text = (
		"⌈ ➕ ᴀᴅᴅ ᴄʜᴀɴɴᴇʟ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Send the channel ID to add it to the force sub list.\n"
		"Example: `-1001234567890`\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Make sure the bot is an admin in the channel!"
	)
	
	markup = InlineKeyboardMarkup([
		[InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="emperor:fs_cancel_add")]
	])
	
	msg = await query.message.edit_text(text, reply_markup=markup)
	
	# Store pending command state
	await store_emperor_state(user.id, "add_channel", chat_id=msg.chat.id, message_id=msg.id)


@bot.on_callback_query(filters.regex(r"^emperor:fs_cancel_add$"))
async def emperor_fs_cancel_add(client, query):
	user = getattr(query, "from_user", None)
	if not user or not await is_emperor(user.id):
		return
		
	await clear_emperor_state(user.id)
	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, query.message.chat.id, 0.4)
	await query.answer("Cancelled.")
	
	# Go back to main manager
	channels = await get_force_sub_channels()
	text = (
		"⌈ 🛡️ ꜰᴏʀᴄᴇ ꜱᴜʙ ᴍᴀɴᴀɢᴇʀ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Manage required channels for force subscription.\n\n"
		"━━━━━━━━━━━━━━\n\n"
		f"Total channels: {len(channels)}"
	)
	if any(c.get("source") == "env" for c in channels):
		text += "\n\n⚠️ Using Environment Fallback Channels"
	markup = build_channel_keyboard(channels, "emperor:fs_manage")
	buttons = list(markup.inline_keyboard)
	buttons.insert(-1, [InlineKeyboardButton("⌈ ➕ ᴀᴅᴅ ᴄʜᴀɴɴᴇʟ ⌋", callback_data="emperor:fs_add")])
	buttons.insert(-1, [InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ⌋", callback_data="emperor:dashboard")])
	
	await query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(buttons))


@bot.on_callback_query(filters.regex(r"^emperor:orders$"))
async def emperor_orders_menu(client, query):
	user = getattr(query, "from_user", None)
	if not user or not await is_emperor(user.id):
		await query.answer("🚫 Emperor access required.", show_alert=True)
		return

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, query.message.chat.id, 0.4)
	await query.answer()
	await clear_emperor_state(user.id)

	text = (
		"⌈ 📦 ᴏʀᴅᴇʀs ᴍᴀɴᴀɢᴇʀ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Select the category of withdrawals to view."
	)

	markup = InlineKeyboardMarkup([
		[
			InlineKeyboardButton("⌈ 👤 ᴘᴇʀsᴏɴᴀʟ ⌋", callback_data="emperor:orders:personal"),
			InlineKeyboardButton("⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ⌋", callback_data="emperor:orders:targeted")
		],
		[
			InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ⌋", callback_data="emperor:dashboard")
		]
	])

	if getattr(query.message, "photo", None) is not None:
		try:
			await query.message.delete()
		except Exception:
			pass
		await client.send_message(user.id, text, reply_markup=markup, parse_mode=ParseMode.HTML)
	else:
		await query.message.edit_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)


@bot.on_callback_query(filters.regex(r"^emperor:orders:personal$"))
async def emperor_orders_personal(client, query):
	user = getattr(query, "from_user", None)
	if not user or not await is_emperor(user.id):
		await query.answer("🚫 Emperor access required.", show_alert=True)
		return

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, query.message.chat.id, 0.4)
	await query.answer()

	from armada.plugins.orders import _render_orders_page
	text, markup = await _render_orders_page(user.id, page=1, target_user_id=user.id, is_emperor_context=True)
	
	import os
	photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "choose_order.png")
	
	try:
		await query.message.delete()
	except Exception:
		pass

	from armada.utils.message_safe import safe_send_photo
	await safe_send_photo(client, user.id, photo_path, caption=text, reply_markup=markup, parse_mode=ParseMode.HTML)


@bot.on_callback_query(filters.regex(r"^emperor:orders:targeted$"))
async def emperor_orders_targeted(client, query):
	user = getattr(query, "from_user", None)
	if not user or not await is_emperor(user.id):
		await query.answer("🚫 Emperor access required.", show_alert=True)
		return

	from armada.utils.ui_transition import pulse_ui
	await pulse_ui(client, query.message.chat.id, 0.4)
	await query.answer()

	await store_emperor_state(user.id, "awaiting_orders_target_username", query.message.chat.id, query.message.id)

	text = (
		"⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ᴏʀᴅᴇʀs ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Please enter the target Username or User ID to view their order history."
	)
	await query.message.edit_text(text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="emperor:orders")]]), parse_mode=ParseMode.HTML)


@bot.on_message(
	filters.private
	& filters.text
	& ~filters.command(["start", "dashboard", "help", "stats", "orders", "redeem", "gift", "gifts", "broadcast", "stop"])
)
async def emperor_fs_text_handler(client, message):
	user = getattr(message, "from_user", None)
	if not user or not await is_emperor(user.id):
		message.continue_propagation()
		return
		
	state = await get_emperor_state(user.id)
	command = state.get("emperor_state")
	
	if command == "add_channel":
		try:
			from armada.utils.ui_transition import pulse_ui
			await pulse_ui(client, message.chat.id, 0.4)
			channel_id = int(message.text.strip())
		except ValueError:
			text = (
				"⌈ 🚫 ɪɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ ⌋\n\n"
				"━━━━━━━━━━━━━━\n\n"
				"Invalid Channel ID. Please provide a valid numeric ID."
			)
			await message.reply(text, parse_mode=ParseMode.HTML)
			return
			
		try:
			chat = await client.get_chat(channel_id)
			title = chat.title
			username = chat.username
			
			bot_member = await chat.get_member("me")
			if bot_member.status.value not in {"administrator", "creator"}:
				text = (
					"⌈ 🚫 ᴀᴄᴄᴇss ᴅᴇɴɪᴇᴅ ⌋\n\n"
					"━━━━━━━━━━━━━━\n\n"
					"Bot is not an admin in that channel."
				)
				await message.reply(text, parse_mode=ParseMode.HTML)
				return
				
		except Exception as e:
			from html import escape
			text = (
				"⌈ 🚫 ᴠᴇʀɪғɪᴄᴀᴛɪᴏɴ ғᴀɪʟᴇᴅ ⌋\n\n"
				"━━━━━━━━━━━━━━\n\n"
				f"Could not verify channel: {escape(str(e))}\n\n"
				"Make sure the bot is an admin."
			)
			await message.reply(text, parse_mode=ParseMode.HTML)
			return
			
		from html import escape
		from armada.database.forcesub_channels import add_or_update_channel
		await add_or_update_channel(channel_id, title=title, username=username)
		await clear_emperor_state(user.id)
		
		text = (
			"⌈ ✅ ᴄᴏᴍᴘʟᴇᴛᴇ ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			f"Channel <b>{escape(str(title or channel_id))}</b> added successfully."
		)
		await message.reply(text, parse_mode=ParseMode.HTML)
		
		chat_id = state.get("emperor_chat_id")
		message_id = state.get("emperor_message_id")
		
		if chat_id and message_id:
			try:
				channels = await get_force_sub_channels()
				text = (
					"⌈ 🛡️ ꜰᴏʀᴄᴇ ꜱᴜʙ ᴍᴀɴᴀɢᴇʀ ⌋\n\n"
					"━━━━━━━━━━━━━━\n\n"
					"Manage required channels for force subscription.\n\n"
					"━━━━━━━━━━━━━━\n\n"
					f"Total channels: {len(channels)}"
				)
				if any(c.get("source") == "env" for c in channels):
					text += "\n\n⚠️ Using Environment Fallback Channels"
				markup = build_channel_keyboard(channels, "emperor:fs_manage")
				buttons = list(markup.inline_keyboard)
				buttons.insert(-1, [InlineKeyboardButton("⌈ ➕ ᴀᴅᴅ ᴄʜᴀɴɴᴇʟ ⌋", callback_data="emperor:fs_add")])
				buttons.insert(-1, [InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ⌋", callback_data="emperor:dashboard")])
				
				await client.edit_message_text(chat_id, message_id, text, reply_markup=InlineKeyboardMarkup(buttons))
			except Exception:
				pass

	elif command == "awaiting_orders_target_username":
		try:
			from armada.utils.ui_transition import pulse_ui
			await pulse_ui(client, message.chat.id, 0.4)
		except Exception:
			pass

		raw_username = message.text.strip().lstrip("@")
		
		from armada.database.users import users_collection
		import re
		recipient_doc = await users_collection.find_one({
			"username": {"$regex": f"^{re.escape(raw_username)}$", "$options": "i"}
		})
		
		if not recipient_doc and raw_username.isdigit():
			from armada.database.users import get_user
			recipient_doc = await get_user(int(raw_username))

		if not recipient_doc:
			text = (
				"⌈ 🚫 ɴᴏᴛ ғᴏᴜɴᴅ ⌋\n\n"
				"━━━━━━━━━━━━━━\n\n"
				"User not found in database. Please enter a valid registered Username or User ID."
			)
			await message.reply(text, parse_mode=ParseMode.HTML)
			return

		target_user_id = recipient_doc["user_id"]
		await clear_emperor_state(user.id)

		from armada.plugins.orders import _render_orders_page
		text, markup = await _render_orders_page(user.id, page=1, target_user_id=target_user_id, is_emperor_context=True)
		
		import os
		photo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "images", "choose_order.png")
		from armada.utils.message_safe import safe_reply_photo
		await safe_reply_photo(message, photo_path, caption=text, reply_markup=markup)

	else:
		message.continue_propagation()
