"""One persistent, shared profile selection and target set for all rooms."""

import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    CONF_AWAY_TEMPERATURE,
    CONF_COMFORT_TEMPERATURE,
    CONF_CONTROL_ENABLED,
    CONF_ECO_TEMPERATURE,
    CONF_HYSTERESIS,
    CONF_IDLE_TEMPERATURE,
    CONF_LEARNING_ENABLED,
    CONF_NIGHT_TEMPERATURE,
    CONF_NORMAL_TEMPERATURE,
    CONF_OVERRIDE_TTL,
    CONF_OVERSHOOT_LIMIT,
    CONF_PREHEAT_MAX_HOURS,
    CONF_PROFILE,
    DEFAULTS,
    DOMAIN,
    PROFILE_MODES,
    PROFILE_SCHEDULE,
)
from .schedule import default_schedule, profile_at, validate_schedule

_LOGGER = logging.getLogger(__name__)


class GlobalProfiles:
    """Persist global profile targets and per-room graphical schedules."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store = Store(hass, 1, f"{DOMAIN}_global_profiles")
        self.values = dict(DEFAULTS)
        self.values[CONF_PROFILE] = PROFILE_SCHEDULE
        self.room_settings: dict[str, dict] = {}
        self.schedules: dict[str, dict] = {}
        self.loaded_from_store = False

    async def async_load(self) -> None:
        stored = await self.store.async_load()
        if stored:
            self.loaded_from_store = True
            self.values.update(stored.get("values", stored))
            self.room_settings = stored.get("room_settings", {})
            self.schedules = stored.get("schedules", {})
            valid_schedules = {}
            for room_id, schedule in self.schedules.items():
                try:
                    valid_schedules[room_id] = validate_schedule(schedule)
                except ValueError:
                    _LOGGER.warning("Ignoring invalid stored weekly schedule for room %s", room_id)
            self.schedules = valid_schedules
        if self.values.get(CONF_PROFILE) not in PROFILE_MODES:
            self.values[CONF_PROFILE] = PROFILE_SCHEDULE

    async def async_update(self, values: dict) -> None:
        for key in (
            CONF_NORMAL_TEMPERATURE,
            CONF_NIGHT_TEMPERATURE,
            CONF_COMFORT_TEMPERATURE,
            CONF_ECO_TEMPERATURE,
            CONF_AWAY_TEMPERATURE,
        ):
            if key in values:
                self.values[key] = float(values[key])
        if values:
            self.loaded_from_store = True
        await self._async_save()

    async def async_update_room(self, room_id: str, values: dict) -> None:
        allowed = {
            CONF_CONTROL_ENABLED, "office_pilot", CONF_IDLE_TEMPERATURE, CONF_HYSTERESIS,
            CONF_OVERSHOOT_LIMIT, CONF_PREHEAT_MAX_HOURS, CONF_OVERRIDE_TTL,
            CONF_LEARNING_ENABLED,
        }
        current = dict(self.room_settings.get(room_id, {}))
        current.update({key: value for key, value in values.items() if key in allowed})
        self.room_settings[room_id] = current
        await self._async_save()

    async def async_set_schedule(self, room_id: str, schedule: object) -> None:
        self.schedules[room_id] = validate_schedule(schedule)
        await self._async_save()

    async def _async_save(self) -> None:
        await self.store.async_save({
            "values": self.values,
            "room_settings": self.room_settings,
            "schedules": self.schedules,
        })

    async def async_set_profile(self, profile: str) -> None:
        if profile in PROFILE_MODES:
            self.values[CONF_PROFILE] = profile
            await self._async_save()

    @property
    def profile(self) -> str:
        return self.values[CONF_PROFILE]

    def active_profile(self, room_id: str, now) -> str:
        mode = self.profile
        if mode != PROFILE_SCHEDULE:
            return mode
        schedule = self.schedules.get(room_id, default_schedule())
        return profile_at(schedule, now)

    def target(self, room_id: str, now) -> float:
        profile = self.active_profile(room_id, now)
        key = {
            "normal": CONF_NORMAL_TEMPERATURE,
            "night": CONF_NIGHT_TEMPERATURE,
            "comfort": CONF_COMFORT_TEMPERATURE,
            "eco": CONF_ECO_TEMPERATURE,
            "away": CONF_AWAY_TEMPERATURE,
        }[profile]
        return float(self.values[key])

