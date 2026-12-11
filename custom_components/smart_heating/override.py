"""In-memory room overrides with explicit source priority and expiry."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .const import OVERRIDE_PRIORITIES


@dataclass
class Override:
    temperature: float
    source: str
    expires_at: datetime

    @property
    def priority(self) -> int:
        return OVERRIDE_PRIORITIES.get(self.source, 0)


def active_override(override: Override | None, now: datetime) -> Override | None:
    if override is None or override.expires_at <= now:
        return None
    return override


def make_override(temperature: float, source: str, now: datetime, ttl: timedelta) -> Override:
    if source not in OVERRIDE_PRIORITIES:
        raise ValueError(f"Unsupported override source: {source}")
    return Override(temperature, source, now + ttl)

