"""Pure helpers for the integration's stored weekly schedules."""

from __future__ import annotations

from datetime import datetime, timedelta

from .const import PROFILES

MINUTES_PER_DAY = 24 * 60


def default_schedule() -> dict[str, list[dict[str, str]]]:
    """Return a safe all-day comfort schedule for each weekday."""
    return {str(day): [{"start": "00:00", "profile": "comfort"}] for day in range(7)}


def validate_schedule(value: object) -> dict[str, list[dict[str, str]]]:
    """Validate and normalize a 7-day schedule from the panel."""
    if not isinstance(value, dict):
        raise ValueError("schedule must be an object")
    normalized: dict[str, list[dict[str, str]]] = {}
    for day in range(7):
        rows = value.get(str(day), value.get(day))
        if not isinstance(rows, list) or not rows or len(rows) > 24:
            raise ValueError("every weekday needs 1 to 24 time stages")
        stages: list[dict[str, str]] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("each time stage must be an object")
            start = row.get("start")
            profile = row.get("profile")
            if not isinstance(start, str) or len(start) != 5 or start[2] != ":":
                raise ValueError("stage start must use HH:MM")
            try:
                hour, minute = (int(part) for part in start.split(":"))
            except (TypeError, ValueError) as err:
                raise ValueError("stage start must use HH:MM") from err
            if not 0 <= hour < 24 or minute not in range(0, 60, 5):
                raise ValueError("time stages use 5-minute steps from 00:00 to 23:55")
            if profile not in PROFILES:
                raise ValueError("unknown heating profile")
            stages.append({"start": f"{hour:02d}:{minute:02d}", "profile": profile})
        stages.sort(key=lambda stage: _minute(stage["start"]))
        if stages[0]["start"] != "00:00" or len({_minute(s["start"]) for s in stages}) != len(stages):
            raise ValueError("each weekday must start at 00:00 with unique start times")
        normalized[str(day)] = stages
    return normalized


def profile_at(schedule: dict, when: datetime) -> str:
    """Return the profile active at a local datetime."""
    stages = schedule.get(str(when.weekday()), [{"start": "00:00", "profile": "comfort"}])
    minute = when.hour * 60 + when.minute
    active = stages[0]["profile"]
    for stage in stages:
        if _minute(stage["start"]) > minute:
            break
        active = stage["profile"]
    return active


def next_transition(schedule: dict, when: datetime) -> tuple[datetime, str] | None:
    """Return the next scheduled profile transition within the next week."""
    midnight = when.replace(hour=0, minute=0, second=0, microsecond=0)
    for offset in range(8):
        day = midnight + timedelta(days=offset)
        for stage in schedule.get(str(day.weekday()), []):
            moment = day + timedelta(minutes=_minute(stage["start"]))
            if moment > when:
                return moment, stage["profile"]
    return None


def _minute(value: str) -> int:
    hour, minute = (int(part) for part in value.split(":"))
    return hour * 60 + minute

