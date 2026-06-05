from datetime import timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def _as_int(value, default: int = 0) -> int:
	try:
		return int(value)
	except (TypeError, ValueError):
		return default


def _format_duration(seconds: int) -> str:
	safe_seconds = max(0, _as_int(seconds, 0))
	return str(timedelta(seconds=safe_seconds))


def _format_float(value: float) -> str:
	formatted = f"{value:.2f}"
	return formatted.rstrip("0").rstrip(".")


def _format_ist_datetime(value) -> str:
	if not value:
		return "Never"
	try:
		if getattr(value, "tzinfo", None) is None:
			value = value.replace(tzinfo=timezone.utc)
		local_dt = value.astimezone(IST)
		time_str = local_dt.strftime("%I:%M %p").lstrip('0')
		return local_dt.strftime(f"%d %b %Y, {time_str} IST")
	except Exception:
		return str(value)


def format_global_stats(data) -> str:
	data = data or {}
	return "\n".join(
		[
			"⌈ ⚡ ᴀʀᴍᴀᴅᴀ sʏsᴛᴇᴍ sᴛᴀᴛs ⌋",
			"",
			"<b>👥 Users</b>",
			f"Total: <b>{_as_int(data.get('total_users', 0)):,}</b>  Active: <b>{_as_int(data.get('active_users', 0)):,}</b>",
			f"Deleted: <b>{_as_int(data.get('deleted_users', 0)):,}</b>  Unreachable: <b>{_as_int(data.get('unreachable_users', 0)):,}</b>",
			"",
			"━━━━━━━━━━━━━━",
			"",
			f"<b>📡 Broadcast Health:</b> <b>{float(data.get('broadcast_health', 0.0) or 0.0):.2f}%</b>",
			f"<b>🕒 Last Cleanup:</b> {_format_ist_datetime(data.get('last_cleanup_at'))}",
		]
	)


def format_total_bot_stats(data) -> str:
	data = data or {}
	total_users = _as_int(data.get("total_users", 0))
	total_referrals = _as_int(data.get("total_referrals", 0))
	hearts_distributed = _as_int(data.get("hearts_distributed", 0))
	eyes_distributed = _as_int(data.get("eyes_distributed", 0))
	bonus_claims = _as_int(data.get("bonus_claims", 0))
	total_withdrawals = _as_int(data.get("total_withdrawals", 0))
	return (
		"⌈ 📊 sᴛᴀᴛs ⌋\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>👥 Community</b>\n\n"
		f"<b>👥 Users          {total_users:,}</b>\n"
		f"<b>👥 Referrals      {total_referrals:,}</b>\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>❤️ Withdrawals</b>\n\n"
		f"<b>❤️ Likes          {hearts_distributed:,}</b>\n"
		f"<b>👀 Views          {eyes_distributed:,}</b>\n\n"
		"━━━━━━━━━━━━━━\n\n"
		"<b>📈 Activity</b>\n\n"
		f"<b>🎲 Bonus Claims   {bonus_claims:,}</b>\n"
	)


def format_user_stats_panel(data) -> str:
	data = data or {}
	total_users = _as_int(data.get("total_users_count", 0))
	normal_users = _as_int(data.get("normal_users", 0))
	active_users = _as_int(data.get("active_users", 0))
	total_referrals = _as_int(data.get("total_referrals", 0))
	hearts_distributed = _as_int(data.get("hearts_distributed", 0))
	eyes_distributed = _as_int(data.get("eyes_distributed", 0))
	bonus_claims = _as_int(data.get("bonus_claims", 0))
	total_withdrawals = _as_int(data.get("total_withdrawals", 0))
	conversion_rate = data.get("conversion_rate", 0.0)

	uptime = _as_int(data.get("uptime", 0))
	uptime_days = uptime // 86400
	return "\n".join(
		[
			"⌈ ⚙️ ᴇᴍᴘᴇʀᴏʀ sᴛᴀᴛs ⌋",
			"",
			"<b>👥 Community</b>",
			f"Total: <b>{total_users:,}</b>  Normal: <b>{normal_users:,}</b>  Active: <b>{active_users:,}</b>",
			f"Referrals: <b>{total_referrals:,}</b>",
			"",
			"━━━━━━━━━━━━━━",
			"",
			"<b>📊 Distribution</b>",
			f"❤️ Likes: <b>{hearts_distributed:,}</b>",
			f"👀 Views: <b>{eyes_distributed:,}</b>",
			f"🎲 Bonus Claims: <b>{bonus_claims:,}</b>  💸 Withdrawals: <b>{total_withdrawals:,}</b>",
			"",
			"━━━━━━━━━━━━━━",
			"",
			f"<b>📈 Conversion:</b> {conversion_rate}%  <b>🕒 Uptime:</b> {uptime_days}d",
		]
	)


# Channel/group lifecycle stats and accept counters removed (legacy UI)


def format_single_channel_stats(channel: dict) -> str:
	"""Format stats for a single channel."""
	channel = channel or {}

	title = str(channel.get("channel_title") or channel.get("channel_username") or "").strip()
	if not title:
		link = str(channel.get("channel_link") or "").strip()
		if link:
			clean = link.split("?")[0].rstrip("/")
			if "/" in clean:
				last = clean.rsplit("/", 1)[-1].strip()
				if last:
					title = last
	if not title:
		title = "Channel"

	channel_link = str(channel.get("channel_link") or "").strip()
	# accepted counters removed
	status = str(channel.get("status") or "active").upper()

	raw_time = channel.get("last_accept_time")
	if raw_time:
		try:
			if getattr(raw_time, "tzinfo", None) is None:
				raw_time = raw_time.replace(tzinfo=timezone.utc)
			last_accept_ist = raw_time.astimezone(IST)
			formatted_time = last_accept_ist.strftime("%Y-%m-%d %H:%M:%S")
		except (AttributeError, ValueError, OverflowError, TypeError):
			formatted_time = str(raw_time)
	else:
		formatted_time = "N/A"

	lines = [
		f"📡 **{title}**",
		"",
	]

	if channel_link.startswith("http"):
		lines.append(f"🔗 {channel_link}")
		lines.append("")

	lines.extend([
		f"⚙️ **Status:** {status}",
	])

	return "\n".join(lines)