"""Pure safety and presence policy helpers."""


def window_blocks_heating(states: list[str | None]) -> bool:
    """Treat an open, missing, or invalid window contact as a heating block."""
    return bool(states) and any(state != "off" for state in states)


def household_is_away(states: list[str | None]) -> bool:
    """Only report away when every selected person is explicitly not_home."""
    return bool(states) and all(state == "not_home" for state in states)


def room_presence_clear(states: list[str | None]) -> bool:
    """Unknown room-presence sensors are conservatively treated as occupied."""
    return bool(states) and all(state == "off" for state in states)

