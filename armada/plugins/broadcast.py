import asyncio
import time
from datetime import datetime, timedelta, timezone
from pyrogram.enums import ParseMode
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import FloodWait

from armada.__init__ import (
	bot,
	filters,
	async_user_state_collection,
	logger,
	users_collection,
	active_users_collection,
	channels_collection,
)
from armada.database.broadcast_state import (
	finish_broadcast,
	get_broadcast_state,
	set_broadcast_stop,
	start_broadcast,
	update_broadcast_progress,
	set_broadcast_total,
	set_broadcast_panel,
	set_broadcast_paused,
)
from armada.utils.auth import is_emperor
from armada.utils.access_gate import enforce_access
from armada.utils.ui_transition import pulse_ui
from armada.utils.broadcast_helper import send_broadcast_from_message

BROADCAST_LOCK = asyncio.Lock()
LOCAL_BROADCAST_RUNNING = False

# ── Keyboards ────────────────────────────────────────────────────────────────

def get_main_menu_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([
		[
			InlineKeyboardButton("⌈ ⚡ ᴀʟʟ ᴜsᴇʀs ⌋", callback_data="broadcast_v2:target:all"),
			InlineKeyboardButton("⌈ 👤 ɴᴏʀᴍᴀʟ ᴜsᴇʀs ⌋", callback_data="broadcast_v2:target:normal")
		],
		[
			InlineKeyboardButton("⌈ 🧿 ᴀᴄᴛɪᴠᴇ ᴜsᴇʀs ⌋", callback_data="broadcast_v2:target:active"),
			InlineKeyboardButton("⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ᴜsᴇʀ ⌋", callback_data="broadcast_v2:target:user")
		],
		[
			InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="close")
		]
	])


def get_active_timeframe_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([
		[InlineKeyboardButton("⌈ 📅 ɴᴏᴡ (24ʜ) ⌋", callback_data="broadcast_v2:active:1")],
		[InlineKeyboardButton("⌈ 📅 ʟᴀsᴛ 7 ᴅᴀʏs ⌋", callback_data="broadcast_v2:active:7")],
		[InlineKeyboardButton("⌈ 📅 ʟᴀsᴛ 30 ᴅᴀʏs ⌋", callback_data="broadcast_v2:active:30")],
		[InlineKeyboardButton("⌈ 🔙 ʙᴀᴄᴋ ⌋", callback_data="broadcast_v2:back")]
	])


def get_confirm_keyboard() -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([
		[
			InlineKeyboardButton("⌈ 🚀 ᴄᴏɴғɪʀᴍ ⌋", callback_data="broadcast_v2:confirm"),
			InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="broadcast_v2:cancel")
		]
	])


def get_runtime_keyboard(paused: bool) -> InlineKeyboardMarkup:
	if paused:
		return InlineKeyboardMarkup([
			[
				InlineKeyboardButton("⌈ ▶️ ʀᴇsᴜᴍᴇ ⌋", callback_data="broadcast_v2:resume"),
				InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="broadcast_v2:stop_run")
			]
		])
	return InlineKeyboardMarkup([
		[
			InlineKeyboardButton("⌈ ⏸ ᴘᴀᴜsᴇ ⌋", callback_data="broadcast_v2:pause"),
			InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="broadcast_v2:stop_run")
		]
	])


# ── Text Renderers ───────────────────────────────────────────────────────────

def _runtime_text(label: str, sent: int, failed: int, blocked: int, total: int, paused: bool) -> str:
	status = "⌈ 🟡 ᴘᴀᴜsᴇᴅ ⌋" if paused else "⌈ 🟢 ᴀᴄᴛɪᴠᴇ ⌋"
	return (
		f"⌈ 📣 ʙʀᴏᴀᴅᴄᴀsᴛ ʀᴜɴᴛɪᴍᴇ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		f"🎯 Audience       {label}\n"
		f"⏱ Status         {status}\n"
		f"📦 Total          {total}\n\n"
		"━━━━━━━━━━━━━━\n\n"
		f"✅ Delivered      {sent}\n"
		f"❌ Failed         {failed}\n"
		f"🚫 Blocked        {blocked}"
	)


# ── State Helpers ────────────────────────────────────────────────────────────

async def _clear_broadcast_state(user_id: int):
	await async_user_state_collection.update_one(
		{"user_id": int(user_id)},
		{
			"$unset": {
				"broadcast_v2_target": "",
				"broadcast_v2_days": "",
				"broadcast_v2_target_id": "",
				"broadcast_v2_chat_id": "",
				"broadcast_v2_msg_id": "",
				"mode": "",
			}
		}
	)


# ── Interactive Background Broadcast Execution ────────────────────────────────

async def _run_broadcast_task(client, user_id: int, chat_id: int, message_id: int, state_doc: dict, status_msg):
	global LOCAL_BROADCAST_RUNNING

	try:
		async with BROADCAST_LOCK:
			state = await get_broadcast_state()
			if state.get("running"):
				try:
					text = (
						"⌈ 🚫 ʙʀᴏᴀᴅᴄᴀsᴛ ᴀᴄᴛɪᴠᴇ ⌋\n\n"
						"━━━━━━━━━━━━━━\n\n"
						"A broadcast is already running."
					)
					await status_msg.edit_text(text)
				except Exception:
					pass
				return
			await start_broadcast()
			LOCAL_BROADCAST_RUNNING = True

		target = state_doc.get("broadcast_v2_target")
		days = state_doc.get("broadcast_v2_days")
		target_id = state_doc.get("broadcast_v2_target_id")

		user_docs = []
		label = ""
		if target == "all":
			label = "⌈ ⚡ ᴀʟʟ ᴜsᴇʀs ⌋"
			user_docs = await users_collection.find({}, {"_id": 0, "user_id": 1}).to_list(length=None)
		elif target == "normal":
			label = "⌈ 👤 ɴᴏʀᴍᴀʟ ᴜsᴇʀs ⌋"
			user_docs = await users_collection.find({"account_status": "normal"}, {"_id": 0, "user_id": 1}).to_list(length=None)
		elif target == "active":
			if days == 1:
				label = "⌈ 🧿 ᴀᴄᴛɪᴠᴇ ᴜsᴇʀs (ɴᴏᴡ) ⌋"
				cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
			else:
				label = f"⌈ 🧿 ᴀᴄᴛɪᴠᴇ ᴜsᴇʀs ({days}ᴅ) ⌋"
				cutoff = datetime.now(timezone.utc) - timedelta(days=days)
			user_docs = await users_collection.find({"last_active": {"$gte": cutoff}}, {"_id": 0, "user_id": 1}).to_list(length=None)
		elif target == "user":
			label = f"⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ᴜsᴇʀ ({target_id}) ⌋"
			user_docs = [{"user_id": int(target_id)}]

		total_targets = len(user_docs)
		await set_broadcast_total(total_targets)
		await set_broadcast_panel(int(status_msg.chat.id), int(status_msg.id))

		last_panel_update = time.time() - 10

		async def progress_callback(sent: int, failed: int, blocked: int = 0):
			# Throttled DB progress & panel update (max once every 5 seconds)
			nonlocal last_panel_update
			now = time.time()
			if now - last_panel_update >= 5:
				last_panel_update = now
				await update_broadcast_progress(sent, failed, blocked)
				try:
					s = await get_broadcast_state()
					paused = bool(s.get("paused", False))
					await client.edit_message_text(
						int(status_msg.chat.id),
						int(status_msg.id),
						_runtime_text(label, sent, failed, blocked, total_targets, paused),
						reply_markup=get_runtime_keyboard(paused),
					)
				except Exception:
					pass

		async def stop_checker() -> bool:
			while True:
				s = await get_broadcast_state()
				if bool(s.get("stop", False)):
					return True
				if bool(s.get("paused", False)):
					await asyncio.sleep(1)
					continue
				return False

		result = {"success": 0, "failed": 0, "blocked": 0}
		start_time = time.time()

		logger.info("Broadcast V2 started — audience: %s", label)

		try:
			result = await send_broadcast_from_message(
				client,
				user_docs,
				chat_id,
				message_id,
				hide_forward=True,
				state={
					"progress_callback": progress_callback,
					"stop_checker": stop_checker,
				},
			)
		finally:
			end_time = time.time()
			duration_secs = int(end_time - start_time)
			mins, secs = divmod(duration_secs, 60)
			runtime_str = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"

			s = await get_broadcast_state()
			was_cancelled = bool(s.get("stop", False))
			title = "⌈ ❌ ʙʀᴏᴀᴅᴄᴀsᴛ ᴄᴀɴᴄᴇʟʟᴇᴅ ⌋" if was_cancelled else "⌈ ✅ ʙʀᴏᴀᴅᴄᴀsᴛ ᴄᴏᴍᴘʟᴇᴛᴇᴅ ⌋"

			final_sent = result.get("success", 0)
			final_failed = result.get("failed", 0)
			final_blocked = result.get("blocked", 0)

			final_text = (
				f"{title}\n\n"
				"━━━━━━━━━━━━━━\n\n"
				f"🎯 Audience       {label}\n\n"
				"━━━━━━━━━━━━━━\n\n"
				f"📬 Delivered      {final_sent}\n"
				f"🪫 Failed         {final_failed}\n"
				f"🚫 Blocked        {final_blocked}\n\n"
				"━━━━━━━━━━━━━━\n\n"
				f"📈 Total          {final_sent + final_failed + final_blocked} / {total_targets}\n"
				f"⏱ Runtime        {runtime_str}"
			)

			try:
				await client.edit_message_text(
					int(status_msg.chat.id),
					int(status_msg.id),
					final_text,
					reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⌈ ❌ ᴄʟᴏsᴇ ⌋", callback_data="broadcast_v2:close_run")]]),
				)
			except Exception:
				pass

			await finish_broadcast(final_sent, final_failed, final_blocked)
			LOCAL_BROADCAST_RUNNING = False
	except Exception as e:
		logger.exception("CRITICAL ERROR IN BROADCAST TASK: %s", e)
		print(f"CRITICAL ERROR IN BROADCAST TASK: {e}", flush=True)
		import traceback
		traceback.print_exc()
		if LOCAL_BROADCAST_RUNNING:
			try:
				await finish_broadcast(0, 0, 0)
			except Exception:
				pass
		LOCAL_BROADCAST_RUNNING = False


# ── /broadcast command & dashboard callback ──────────────────────────────────

@bot.on_message(filters.private & filters.command("broadcast"))
async def broadcast_command(client, message):
	if not await enforce_access(client, message):
		return

	user_id = int(message.from_user.id)
	if not await is_emperor(user_id):
		await message.reply("🚫 Emperor access required.")
		return

	reply = getattr(message, "reply_to_message", None)
	if reply:
		# Quick flow: reply to a target message
		await _save_broadcast_pending_reply(user_id, reply.chat.id, reply.id)
	else:
		await _clear_broadcast_state(user_id)

	await message.reply(
		"⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ sʏsᴛᴇᴍ v2 ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Select target audience:",
		reply_markup=get_main_menu_keyboard(),
	)


@bot.on_callback_query(filters.regex(r"^emperor:broadcast$"))
async def emperor_broadcast_dashboard(client, callback_query):
	user_id = int(callback_query.from_user.id)
	if not await is_emperor(user_id):
		await callback_query.answer("🚫 Emperor access required.", show_alert=True)
		return

	await _clear_broadcast_state(user_id)
	await callback_query.message.edit_text(
		"⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ sʏsᴛᴇᴍ v2 ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Select target audience:",
		reply_markup=get_main_menu_keyboard(),
	)
	await callback_query.answer()


# Helper to store reply info
async def _save_broadcast_pending_reply(user_id: int, chat_id: int, message_id: int):
	await async_user_state_collection.update_one(
		{"user_id": int(user_id)},
		{
			"$set": {
				"broadcast_v2_chat_id": int(chat_id),
				"broadcast_v2_msg_id": int(message_id),
				"mode": "broadcast_v2:awaiting_target_selection",
			}
		},
		upsert=True,
	)


# ── Target selection callbacks ────────────────────────────────────────────────

@bot.on_callback_query(filters.regex(r"^broadcast_v2:target:(all|normal|active|user)$"))
async def target_selection_callback(client, callback_query):
	user_id = int(callback_query.from_user.id)
	if not await is_emperor(user_id):
		await callback_query.answer("🚫 Emperor access required.", show_alert=True)
		return

	target = callback_query.matches[0].group(1)

	# Fetch existing state doc (to see if there's a pre-populated reply message)
	state_doc = await async_user_state_collection.find_one({"user_id": user_id}) or {}

	if target == "active":
		await callback_query.message.edit_text(
			"⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ sʏsᴛᴇᴍ v2 ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"Select Active Timeframe:",
			reply_markup=get_active_timeframe_keyboard(),
		)
		await callback_query.answer()
		return

	if target == "user":
		await async_user_state_collection.update_one(
			{"user_id": user_id},
			{
				"$set": {
					"mode": "broadcast_v2:awaiting_target_user",
					"broadcast_v2_target": "user",
				}
			},
			upsert=True,
		)
		await callback_query.message.edit_text(
			"⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ sʏsᴛᴇᴍ v2 ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"Target: Targeted User\n\n"
			"Please enter the User ID or @username of the target user:",
			reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="broadcast_v2:cancel")]]),
		)
		await callback_query.answer()
		return

	# All / Normal targets
	await async_user_state_collection.update_one(
		{"user_id": user_id},
		{
			"$set": {
				"broadcast_v2_target": target,
			}
		},
		upsert=True,
	)

	# Check if we already have a message (reply flow)
	if state_doc.get("broadcast_v2_msg_id"):
		await _transition_to_preview(client, callback_query.message, user_id, target, None)
	else:
		# Interactive flow: prompt for message
		await async_user_state_collection.update_one(
			{"user_id": user_id},
			{"$set": {"mode": "broadcast_v2:awaiting_message"}}
		)
		audience_display = "All Users" if target == "all" else "Normal Users"
		await callback_query.message.edit_text(
			f"⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ sʏsᴛᴇᴍ v2 ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			f"Target: {audience_display}\n\n"
			"Please send the message you want to broadcast.\n"
			"You can send text, formatting, or media.",
			reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="broadcast_v2:cancel")]]),
		)
	await callback_query.answer()


@bot.on_callback_query(filters.regex(r"^broadcast_v2:active:(1|7|30)$"))
async def active_timeframe_callback(client, callback_query):
	user_id = int(callback_query.from_user.id)
	if not await is_emperor(user_id):
		await callback_query.answer("🚫 Emperor access required.", show_alert=True)
		return

	days = int(callback_query.matches[0].group(1))
	state_doc = await async_user_state_collection.find_one({"user_id": user_id}) or {}

	await async_user_state_collection.update_one(
		{"user_id": user_id},
		{
			"$set": {
				"broadcast_v2_target": "active",
				"broadcast_v2_days": days,
			}
		},
		upsert=True,
	)

	# Check if reply flow
	if state_doc.get("broadcast_v2_msg_id"):
		await _transition_to_preview(client, callback_query.message, user_id, "active", days)
	else:
		await async_user_state_collection.update_one(
			{"user_id": user_id},
			{"$set": {"mode": "broadcast_v2:awaiting_message"}}
		)
		tf_str = "Now (24h)" if days == 1 else f"Last {days} days"
		await callback_query.message.edit_text(
			f"⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ sʏsᴛᴇᴍ v2 ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			f"Target: Active Users ({tf_str})\n\n"
			"Please send the message you want to broadcast.\n"
			"You can send text, formatting, or media.",
			reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="broadcast_v2:cancel")]]),
		)
	await callback_query.answer()


@bot.on_callback_query(filters.regex(r"^broadcast_v2:back$"))
async def back_to_main_menu(client, callback_query):
	user_id = int(callback_query.from_user.id)
	if not await is_emperor(user_id):
		await callback_query.answer("🚫 Emperor access required.", show_alert=True)
		return

	await callback_query.message.edit_text(
		"⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ sʏsᴛᴇᴍ v2 ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Select target audience:",
		reply_markup=get_main_menu_keyboard(),
	)
	await callback_query.answer()


# ── Interactive Text/Message Input Handlers ──────────────────────────────────

@bot.on_message(
	filters.private
	& ~filters.command(["start", "dashboard", "help", "stats", "orders", "redeem", "gift", "gifts", "broadcast", "stop"])
)
async def broadcast_v2_text_message_handler(client, message):
	user = getattr(message, "from_user", None)
	if not user:
		message.continue_propagation()
		return

	user_id = int(user.id)
	if not await is_emperor(user_id):
		message.continue_propagation()
		return

	state_doc = await async_user_state_collection.find_one({"user_id": user_id}) or {}
	mode = state_doc.get("mode")

	if mode == "broadcast_v2:awaiting_target_user":
		raw_input = message.text.strip() if message.text else ""
		target_id = None
		username_resolved = None

		if raw_input.lstrip("-").isdigit():
			target_id = int(raw_input)
		else:
			username = raw_input.lstrip("@")
			try:
				target_user = await client.get_users(username)
				target_id = int(target_user.id)
				username_resolved = target_user.username
			except Exception:
				text = (
					"⌈ 🚫 ɴᴏᴛ ғᴏᴜɴᴅ ⌋\n\n"
					"━━━━━━━━━━━━━━\n\n"
					f"Could not resolve user '{raw_input}'.\n\n"
					"Please enter a valid User ID or @username:"
				)
				await message.reply(
					text,
					reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="broadcast_v2:cancel")]]),
				)
				return

		# Resolved target successfully
		await async_user_state_collection.update_one(
			{"user_id": user_id},
			{
				"$set": {
					"broadcast_v2_target_id": target_id,
					"mode": "broadcast_v2:awaiting_message",
				}
			}
		)

		target_display = f"ID: {target_id}" + (f" (@{username_resolved})" if username_resolved else "")
		await message.reply(
			f"⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ sʏsᴛᴇᴍ v2 ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			f"Target: Targeted User ({target_display})\n\n"
			"Please send the message you want to broadcast.\n"
			"You can send text, formatting, or media.",
			reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⌈ ❌ ᴄᴀɴᴄᴇʟ ⌋", callback_data="broadcast_v2:cancel")]]),
		)
		return

	if mode == "broadcast_v2:awaiting_message":
		# Capturing the message
		target = state_doc.get("broadcast_v2_target")
		days = state_doc.get("broadcast_v2_days")

		await async_user_state_collection.update_one(
			{"user_id": user_id},
			{
				"$set": {
					"broadcast_v2_chat_id": int(message.chat.id),
					"broadcast_v2_msg_id": int(message.id),
				}
			}
		)

		status_sent = await message.reply("⏳ Processing preview...")
		await _transition_to_preview(client, status_sent, user_id, target, days)
		return

	# Fallthrough to other handlers
	message.continue_propagation()


# ── Preview & Confirmation Flow ──────────────────────────────────────────────

async def _transition_to_preview(client, edit_msg, user_id: int, target: str, days: int | None):
	state_doc = await async_user_state_collection.find_one({"user_id": user_id}) or {}
	chat_id = state_doc.get("broadcast_v2_chat_id")
	msg_id = state_doc.get("broadcast_v2_msg_id")
	target_id = state_doc.get("broadcast_v2_target_id")

	label = ""
	count = 0
	if target == "all":
		label = "⌈ ⚡ ᴀʟʟ ᴜsᴇʀs ⌋"
		count = await users_collection.count_documents({})
	elif target == "normal":
		label = "⌈ 👤 ɴᴏʀᴍᴀʟ ᴜsᴇʀs ⌋"
		count = await users_collection.count_documents({"account_status": "normal"})
	elif target == "active":
		if days == 1:
			label = "⌈ 🧿 ᴀᴄᴛɪᴠᴇ ᴜsᴇʀs (ɴᴏᴡ) ⌋"
			cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
		else:
			label = f"⌈ 🧿 ᴀᴄᴛɪᴠᴇ ᴜsᴇʀs ({days}ᴅ) ⌋"
			cutoff = datetime.now(timezone.utc) - timedelta(days=days)
		count = await users_collection.count_documents({"last_active": {"$gte": cutoff}})
	elif target == "user":
		label = f"⌈ 🎯 ᴛᴀʀɢᴇᴛᴇᴅ ᴜsᴇʀ ({target_id}) ⌋"
		count = 1

	try:
		await edit_msg.edit_text(
			"⌈ 📢 ʙʀᴏᴀᴅᴄᴀsᴛ ᴘʀᴇᴠɪᴇᴡ ⌋\n\n"
			"━━━━━━━━━━━━━━\n\n"
			"The message below will be sent to the selected audience:"
		)
	except Exception:
		pass

	# Send the copied preview message
	preview_msg = await client.copy_message(user_id, chat_id, msg_id)

	# Transition to confirming mode
	await async_user_state_collection.update_one(
		{"user_id": user_id},
		{
			"$set": {
				"mode": "broadcast_v2:confirming",
				"broadcast_v2_preview_msg_id": int(preview_msg.id),
			}
		}
	)

	# Send final confirmation options
	confirm_text = (
		"⌈ 📢 ᴄᴏɴғɪʀᴍ ʙʀᴏᴀᴅᴄᴀsᴛ ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		f"Audience: {label}\n"
		f"Target Count: {count} users\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"Are you sure you want to start this broadcast?"
	)
	await client.send_message(user_id, confirm_text, reply_markup=get_confirm_keyboard())


# ── Confirmation & Control Callbacks ─────────────────────────────────────────

@bot.on_callback_query(filters.regex(r"^broadcast_v2:(confirm|cancel|pause|resume|stop_run|close_run)$"))
async def broadcast_v2_control_callbacks(client, callback_query):
	user_id = int(callback_query.from_user.id)
	if not await is_emperor(user_id):
		await callback_query.answer("🚫 Emperor access required.", show_alert=True)
		return

	action = callback_query.matches[0].group(1)
	state_doc = await async_user_state_collection.find_one({"user_id": user_id}) or {}

	if action == "cancel":
		# Clean up preview messages if confirming
		preview_id = state_doc.get("broadcast_v2_preview_msg_id")
		if preview_id:
			try:
				await client.delete_messages(user_id, [preview_id])
			except Exception:
				pass
		try:
			await callback_query.message.delete()
		except Exception:
			pass
		await _clear_broadcast_state(user_id)
		await callback_query.answer("❌ Broadcast cancelled.")
		return

	if action == "confirm":
		chat_id = state_doc.get("broadcast_v2_chat_id")
		msg_id = state_doc.get("broadcast_v2_msg_id")
		if not chat_id or not msg_id:
			await callback_query.answer("⚠️ Session expired. Please run /broadcast again.", show_alert=True)
			return

		await _clear_broadcast_state(user_id)
		await callback_query.answer("🚀 Starting broadcast...")

		# Convert the confirmation message into the runtime panel
		await callback_query.message.edit_text(
			"⏳ Initializing broadcast runtime...",
			reply_markup=get_runtime_keyboard(False)
		)

		# Start background task
		asyncio.create_task(
			_run_broadcast_task(client, user_id, chat_id, msg_id, state_doc, callback_query.message)
		)
		return

	if action == "pause":
		await set_broadcast_paused(True)
		await callback_query.answer("⏸ Broadcast paused.")
		# Update keyboard
		try:
			await callback_query.message.edit_reply_markup(get_runtime_keyboard(True))
		except Exception:
			pass
		return

	if action == "resume":
		await set_broadcast_paused(False)
		await callback_query.answer("▶ Broadcast resumed.")
		# Update keyboard
		try:
			await callback_query.message.edit_reply_markup(get_runtime_keyboard(False))
		except Exception:
			pass
		return

	if action == "stop_run":
		await set_broadcast_stop(True)
		await callback_query.answer("🛑 Cancel request sent.")
		return

	if action == "close_run":
		try:
			await callback_query.message.delete()
		except Exception:
			pass
		await callback_query.answer()
		return
