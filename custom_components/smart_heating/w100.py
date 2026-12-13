"""Pure helpers for routing and expiring W100 setpoint changes."""

from datetime import datetime, timedelta


def next_reset(now: datetime) -> datetime:
    """Return the next local 03:30 reset, including across midnight."""
    reset_at = now.replace(hour=3, minute=30, second=0, microsecond=0)
    if now >= reset_at:
        reset_at += timedelta(days=1)
    return reset_at


def make_temporary_session(
    existing: dict | None,
    entity_id: str,
    room_ids: list[str],
    temperature: float,
    now: datetime,
) -> dict | None:
    """Update the temporary value while preserving its first reset deadline."""
    if not 5 <= temperature <= 30:
        return None
    expiry = None
    if existing and existing.get("entity_id") == entity_id:
        try:
            candidate = datetime.fromisoformat(existing["expires_at"])
            if candidate > now:
                expiry = candidate
        except (KeyError, TypeError, ValueError):
            pass
    expiry = expiry or next_reset(now)
    unique_room_ids = list(dict.fromkeys(room_ids))
    return {
        "entity_id": entity_id,
        "room_ids": unique_room_ids,
        "all_rooms": not bool(unique_room_ids),
        "temperature": round(float(temperature), 1),
        "expires_at": expiry.isoformat(),
    }


def session_targets_room(session: dict | None, room_id: str, now: datetime) -> bool:
    """Whether an unexpired temporary W100 target applies to this room."""
    if not session:
        return False
    try:
        expires_at = datetime.fromisoformat(session["expires_at"])
    except (KeyError, TypeError, ValueError):
        return False
    try:
        return expires_at > now and (
            bool(session.get("all_rooms")) or room_id in session.get("room_ids", [])
        )
    except TypeError:
        return False


def temporary_target(
    base_target: float,
    room_id: str,
    now: datetime,
    room_sessions: dict[str, dict],
    global_session: dict | None = None,
) -> float:
    """Apply the active W100 value as this room's temporary current target."""
    session = room_sessions.get(room_id)
    if not session_targets_room(session, room_id, now):
        session = global_session
    if not session_targets_room(session, room_id, now):
        return base_target
    try:
        temperature = float(session["temperature"])
    except (KeyError, TypeError, ValueError):
        return base_target
    return temperature if 5 <= temperature <= 30 else base_target


def changed_setpoint(entity_id: str, old_state, new_state) -> float | None:
    """Read a changed climate setpoint or numeric helper value; ignore noise."""
    if old_state is None or new_state is None:
        return None
    if entity_id.startswith("climate."):
        old_value = old_state.attributes.get("temperature")
        new_value = new_state.attributes.get("temperature")
        if old_value == new_value:
            return None
    else:
        old_value, new_value = old_state.state, new_state.state
        if old_value == new_value:
            return None
    try:
        value = float(new_value)
    except (TypeError, ValueError):
        return None
    return value if 5 <= value <= 30 else None
