from typing import Any, Iterable, cast

from armada.__init__ import FloodWait, asyncio, active_users_collection, channels_collection, logger
from armada.database.system import record_broadcast_outcomes, set_last_broadcast_status
from armada.database.users import users_collection, mark_user_blocked


_BLOCKED_ERROR_NAMES = {
	"Forbidden",
	"ChatWriteForbidden",
	"UserIsBlocked",
	"InputUserDeactivated",
	"UserDeactivated",
	"PeerIdInvalid",
}


def _looks_blocked_error(exc: Exception) -> bool:
	name = type(exc).__name__
	if name in _BLOCKED_ERROR_NAMES:
		return True
	text = str(exc).lower()
	return any(token in text for token in ("blocked", "forbidden", "deactivated", "write forbidden"))


def _extract_user_id(user: Any) -> int | None:
	if isinstance(user, int):
		return user
	if isinstance(user, dict):
		user_id = user.get("user_id")
		if user_id is None:
			return None
		try:
			return int(user_id)
		except (TypeError, ValueError):
			return None
	return None


async def _invoke_progress_callback(callback: Any, success: int, failed: int, blocked: int) -> None:
	if not callback or not callable(callback):
		return

	import inspect
	is_async = asyncio.iscoroutinefunction(callback) or (
		hasattr(callback, "__call__") and asyncio.iscoroutinefunction(callback.__call__)
	)

	accepts_blocked = False
	sig_inspected = False
	try:
		sig = inspect.signature(callback)
		params = list(sig.parameters.values())
		has_var_args = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
		if has_var_args:
			accepts_blocked = True
		else:
			pos_params = [
				p for p in params
				if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
			]
			if len(pos_params) >= 3:
				accepts_blocked = True
		sig_inspected = True
	except Exception:
		pass

	if sig_inspected:
		if accepts_blocked:
			if is_async:
				await cast(Any, callback(success, failed, blocked))
			else:
				callback(success, failed, blocked)
		else:
			if is_async:
				await cast(Any, callback(success, failed))
			else:
				callback(success, failed)
	else:
		# Fallback if signature could not be inspected
		try:
			if is_async:
				await cast(Any, callback(success, failed, blocked))
			else:
				callback(success, failed, blocked)
		except TypeError as e:
			err_str = str(e)
			if any(msg in err_str for msg in ("positional argument", "takes", "parameter", "given")):
				if is_async:
					await cast(Any, callback(success, failed))
				else:
					callback(success, failed)
			else:
				raise


async def _send_broadcast_with_sender(client, users: Iterable[Any], sender, state=None) -> dict:
	success = 0
	failed = 0
	blocked = 0
	pending_ok = 0
	pending_fail = 0
	flush_every = 10

	async def _flush_outcomes(force: bool = False) -> None:
		nonlocal pending_ok, pending_fail
		if force or (pending_ok + pending_fail) >= flush_every:
			if pending_ok or pending_fail:
				await record_broadcast_outcomes(pending_ok, pending_fail)
				pending_ok = 0
				pending_fail = 0

	progress_callback: Any = None
	stop_checker: Any = None
	if isinstance(state, dict):
		progress_callback = state.get("progress_callback")
		stop_checker = state.get("stop_checker")
		state["success"] = 0
		state["failed"] = 0
		state["blocked"] = 0
		await _invoke_progress_callback(progress_callback, success, failed, blocked)

	try:
		for user in users:
			if state:
				if isinstance(state, dict) and state.get("stop"):
					break
				if hasattr(state, "is_set") and state.is_set():
					break
			if callable(stop_checker):
				if asyncio.iscoroutinefunction(stop_checker) or (
					hasattr(stop_checker, "__call__") and asyncio.iscoroutinefunction(stop_checker.__call__)
				):
					if await cast(Any, stop_checker()):
						break
				else:
					if stop_checker():
						break

			user_id = _extract_user_id(user)
			if user_id is None:
				failed += 1
				if isinstance(state, dict):
					state["failed"] = failed
				await _invoke_progress_callback(progress_callback, success, failed, blocked)
				continue

			try:
				await sender(user_id)
				success += 1
				pending_ok += 1
				await _flush_outcomes()
				if isinstance(state, dict):
					state["success"] = success
				await _invoke_progress_callback(progress_callback, success, failed, blocked)
			except FloodWait as e:
				wait_for = int(getattr(e, "value", 1) or 1)
				# Sleep in 1s increments so stop/paused flags can be observed during FloodWait
				slept = 0
				while slept < wait_for:
					# If state indicates stop, break out early
					if isinstance(state, dict) and state.get("stop"):
						break
					# If paused, wait until unpaused or stop; but still respect overall wait_for
					if isinstance(state, dict) and state.get("paused"):
						while isinstance(state, dict) and state.get("paused"):
							if state.get("stop"):
								break
							await asyncio.sleep(1)
							slept += 1
							if slept >= wait_for:
								break
						if state.get("stop"):
							break
					# regular 1s sleep step
					await asyncio.sleep(1)
					slept += 1
				try:
					await sender(user_id)
					success += 1
					pending_ok += 1
					await _flush_outcomes()
					if isinstance(state, dict):
						state["success"] = success
					await _invoke_progress_callback(progress_callback, success, failed, blocked)
				except Exception as retry_error:
					logger.warning("Broadcast retry failed for %s: %s", user_id, retry_error)
					if _looks_blocked_error(retry_error):
						try:
							await mark_user_blocked(int(user_id), reason=type(retry_error).__name__)
						except Exception:
							pass
						blocked += 1
					else:
						failed += 1
					pending_fail += 1
					await _flush_outcomes()
					if isinstance(state, dict):
						state["failed"] = failed
						state["blocked"] = blocked
					await _invoke_progress_callback(progress_callback, success, failed, blocked)
			except Exception as send_error:
				logger.warning("Broadcast failed for %s: %s", user_id, send_error)
				if _looks_blocked_error(send_error):
					try:
						await mark_user_blocked(int(user_id), reason=type(send_error).__name__)
					except Exception:
						pass
					blocked += 1
				else:
					failed += 1
				pending_fail += 1
				await _flush_outcomes()
				if isinstance(state, dict):
					state["failed"] = failed
					state["blocked"] = blocked
				await _invoke_progress_callback(progress_callback, success, failed, blocked)
	finally:
		await _flush_outcomes(force=True)

	await set_last_broadcast_status("success" if (failed == 0 and blocked == 0) else "failed")
	return {"success": success, "failed": failed, "blocked": blocked}


async def send_broadcast(client, users: Iterable[Any], message, state=None) -> dict:
	async def _sender(user_id: int):
		await client.send_message(user_id, message)

	return await _send_broadcast_with_sender(client, users, _sender, state=state)


async def send_broadcast_from_message(
	client,
	users: Iterable[Any],
	from_chat_id: int,
	message_id: int,
	hide_forward: bool,
	state=None,
) -> dict:
	from_chat_id = int(from_chat_id)
	message_id = int(message_id)

	async def _sender(user_id: int):
		if hide_forward:
			await client.copy_message(user_id, from_chat_id, message_id)
		else:
			await client.forward_messages(user_id, from_chat_id, [message_id])

	return await _send_broadcast_with_sender(client, users, _sender, state=state)


async def send_active_broadcast(client, message, state=None) -> dict:
	user_docs = await active_users_collection.find(
		{},
		{"_id": 0, "user_id": 1},
	).to_list(length=None)
	return await send_broadcast(client, user_docs, message, state=state)


async def send_active_broadcast_from_message(
	client,
	from_chat_id: int,
	message_id: int,
	hide_forward: bool,
	state=None,
) -> dict:
	user_docs = await active_users_collection.find(
		{},
		{"_id": 0, "user_id": 1},
	).to_list(length=None)
	return await send_broadcast_from_message(client, user_docs, from_chat_id, message_id, hide_forward, state=state)


async def send_all_broadcast(client, message, state=None) -> dict:
	user_docs = await users_collection.find(
		{},
		{"_id": 0, "user_id": 1},
	).to_list(length=None)
	return await send_broadcast(client, user_docs, message, state=state)


async def send_all_broadcast_from_message(
	client,
	from_chat_id: int,
	message_id: int,
	hide_forward: bool,
	state=None,
) -> dict:
	user_docs = await users_collection.find(
		{},
		{"_id": 0, "user_id": 1},
	).to_list(length=None)
	return await send_broadcast_from_message(client, user_docs, from_chat_id, message_id, hide_forward, state=state)


async def send_normal_broadcast(client, message, state=None) -> dict:
	"""Broadcast to all registered users (alias for send_all_broadcast)."""
	user_docs = await users_collection.find(
		{},
		{"_id": 0, "user_id": 1},
	).to_list(length=None)
	return await send_broadcast(client, user_docs, message, state=state)


async def send_normal_broadcast_from_message(
	client,
	from_chat_id: int,
	message_id: int,
	hide_forward: bool,
	state=None,
) -> dict:
	user_docs = await users_collection.find(
		{},
		{"_id": 0, "user_id": 1},
	).to_list(length=None)
	return await send_broadcast_from_message(client, user_docs, from_chat_id, message_id, hide_forward, state=state)


async def send_channels_active_broadcast(client, message, state=None) -> dict:
	"""Broadcast to users who own at least one channel/group in the channels collection."""
	active_ids = await channels_collection.distinct("owner_id")
	user_docs = await users_collection.find(
		{"user_id": {"$in": active_ids}},
		{"_id": 0, "user_id": 1},
	).to_list(length=None)
	return await send_broadcast(client, user_docs, message, state=state)


async def send_channels_active_broadcast_from_message(
	client,
	from_chat_id: int,
	message_id: int,
	hide_forward: bool,
	state=None,
) -> dict:
	"""Broadcast to users who own at least one channel/group in the channels collection."""
	active_ids = await channels_collection.distinct("owner_id")
	user_docs = await users_collection.find(
		{"user_id": {"$in": active_ids}},
		{"_id": 0, "user_id": 1},
	).to_list(length=None)
	return await send_broadcast_from_message(client, user_docs, from_chat_id, message_id, hide_forward, state=state)


async def send_targeted_broadcast(client, target_user_id: int, message, state=None) -> dict:
	"""Broadcast to a single targeted user by user_id."""
	return await send_broadcast(client, [{"user_id": target_user_id}], message, state=state)


async def send_targeted_broadcast_from_message(
	client,
	target_user_id: int,
	from_chat_id: int,
	message_id: int,
	hide_forward: bool,
	state=None,
) -> dict:
	"""Broadcast to a single targeted user by user_id."""
	return await send_broadcast_from_message(
		client,
		[{"user_id": target_user_id}],
		from_chat_id,
		message_id,
		hide_forward,
		state=state,
	)


async def stop_broadcast(state: Any) -> bool:
	if state is None:
		return False

	if isinstance(state, asyncio.Event):
		state.set()
		return True

	if hasattr(state, "set") and callable(getattr(state, "set")):
		state.set()
		return True

	if isinstance(state, dict):
		lock = state.get("lock")
		if isinstance(lock, asyncio.Lock):
			async with lock:
				state["stop"] = True
				return True

		state["stop"] = True
		return True

	if hasattr(state, "stop"):
		setattr(state, "stop", True)
		return True

	return False

