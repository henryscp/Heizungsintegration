"""Pure safety and presence policy helpers."""

import math


def window_blocks_heating(states: list[str | None]) -> bool:
    """Treat an open, missing, or invalid window contact as a heating block."""
    return bool(states) and any(state != "off" for state in states)


def household_is_away(states: list[str | None]) -> bool:
    """Only report away when every selected person is explicitly not_home."""
    return bool(states) and all(state == "not_home" for state in states)


def room_presence_clear(states: list[str | None]) -> bool:
    """Unknown room-presence sensors are conservatively treated as occupied."""
    return bool(states) and all(state == "off" for state in states)


def master_off_blocks(state: str | None) -> bool:
    """The master switch is on only when heating is enabled; invalid states fail safe."""
    if state not in ("on", "off"):
        return True
    return state != "on"


def outdoor_temperature_blocks(state: str | None, cutoff: float, unit: str | None = "°C") -> bool:
    """Block at/above the configured cutoff; invalid readings fail safely."""
    if unit not in ("°C", "C", "℃"):
        return True
    try:
        temperature = float(state)
    except (TypeError, ValueError):
        return True
    if not -60 <= temperature <= 70:
        return True
    return temperature >= cutoff


def valve_protection_allowed(
    master_configured: bool,
    master_state: str | None,
    outdoor_state: str | None,
    outdoor_unit: str | None,
    cutoff: float,
) -> bool:
    """Run the weekly exercise only with heating disabled or warm outdoors."""
    if master_configured and master_state == "off":
        return True
    if outdoor_unit not in ("°C", "C", "℃"):
        return False
    try:
        temperature = float(outdoor_state)
    except (TypeError, ValueError):
        return False
    return math.isfinite(temperature) and -60 <= temperature <= 70 and temperature > cutoff
