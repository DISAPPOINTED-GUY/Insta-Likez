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
		return value.astimezone(IST).strftime("%d %b %Y %H:%M IST")
	except Exception:
		return str(value)


def format_global_stats(data) -> str:
	data = data or {}
	return "\n".join(
		[
			"**⚡ Armada System Stats**",
			"",
			f"**👤 Total Users: {_as_int(data.get('total_users', 0)):,}**",
			f"**⚡ Active Users: {_as_int(data.get('active_users', 0)):,}**",
			"",
			f"**🔎 Successful Lookups: {_as_int(data.get('total_fetched', 0)):,}**",
			f"**🧹 Deleted Users: {_as_int(data.get('deleted_users', 0)):,}**",
			f"**📭 Unreachable Users: {_as_int(data.get('unreachable_users', 0)):,}**",
			"",
			f"**📈 Broadcast Health: {float(data.get('broadcast_health', 0.0) or 0.0):.2f}%**",
			f"**🕒 Last Cleanup: {_format_ist_datetime(data.get('last_cleanup_at'))}**",
		]
	)


def format_total_bot_stats(data) -> str:
	data = data or {}
	historical_users = _as_int(data.get("historical_users", 0))
	successful_lookups = _as_int(data.get("successful_lookups", 0))
	return "\n".join(
		[
			"**📊 Bot Statistics**",
			"",
			f"**👥 Historical Users:** {historical_users:,}",
			f"**🔎 Successful Lookups:** {successful_lookups:,}",
			"",
		]
	)


def format_user_stats_panel(data) -> str:
	data = data or {}
	historical_users = _as_int(data.get("historical_users", 0))
	normal_users = _as_int(data.get("normal_users", 0))
	active_users = _as_int(data.get("active_users", 0))
	deleted_users = _as_int(data.get("deleted_users", 0))
	unreachable_users = _as_int(data.get("unreachable_users", 0))
	successful_lookups = _as_int(data.get("successful_lookups", 0))
	force_sub_channels = _as_int(data.get("force_sub_channels", 0))
	prompt_rules = _as_int(data.get("prompt_rules", 0))
	broadcast_health = float(data.get("broadcast_health", 0.0) or 0.0)
	last_cleanup_at = _format_ist_datetime(data.get("last_cleanup_at"))
	return "\n".join(
		[
			"**📊 Emperor Statistics**",
			"",
			f"**👥 Historical Users:** {historical_users:,}",
			f"**🧍 Normal Users:** {normal_users:,}",
			f"**⚡ Active Users:** {active_users:,}",
			f"**🗑 Deleted Users:** {deleted_users:,}",
			f"**📭 Unreachable Users:** {unreachable_users:,}",
			"",
			f"**🔎 Successful Lookups:** {successful_lookups:,}",
			f"**📡 ForceSub Channels:** {force_sub_channels:,}",
			f"**⚙ Prompt Rules:** {prompt_rules:,}",
			f"**📈 Broadcast Health:** {broadcast_health:.2f}%",
			f"**🕒 Last Cleanup:** {last_cleanup_at}",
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