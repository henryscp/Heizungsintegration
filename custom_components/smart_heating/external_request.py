"""Validation helpers for an external room heating request."""


def active_external_target(signal_state: str | None, target_state: str | None, unit: str | None) -> float | None:
    """Return the requested °C target only while its configured signal is on."""
    if signal_state != "on" or unit not in ("°C", "C", "℃"):
        return None
    try:
        target = float(target_state)
    except (TypeError, ValueError):
        return None
    return target if 5 <= target <= 30 else None
