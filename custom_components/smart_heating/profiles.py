"""One persistent, shared profile selection and target set for all rooms."""

import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_AWAY_TEMPERATURE,
    CONF_COMFORT_TEMPERATURE,
    CONF_CONTROL_ENABLED,
    CONF_ECO_TEMPERATURE,
    CONF_HYSTERESIS,
    CONF_IDLE_TEMPERATURE,
    CONF_LEARNING_ENABLED,
    CONF_HOUSEHOLD_PRESENCE,
    CONF_MASTER_OFF_ENTITY,
    CONF_OUTDOOR_SENSOR,
    CONF_OUTDOOR_CUTOFF,
    CONF_EXTERNAL_TEMP_INPUT,
    CONF_EXTERNAL_TEMP_SYNC,
    CONF_EXTERNAL_TEMP_SOURCE_SELECT,
    CONF_NIGHT_TEMPERATURE,
    CONF_NORMAL_TEMPERATURE,
    CONF_OVERRIDE_TTL,
    CONF_OVERSHOOT_LIMIT,
    CONF_PREHEAT_MAX_HOURS,
    CONF_PRESENCE_TIMEOUT,
    CONF_ROOM_PRESENCE_SENSORS,
    CONF_UNOCCUPIED_PROFILE,
    CONF_WINDOW_SENSORS,
    CONF_PROFILE,
    DEFAULTS,
    DOMAIN,
    PROFILE_MODES,
    PROFILE_SCHEDULE,
)
from .schedule import default_schedule, profile_at, validate_schedule
from .safety import household_is_away
from .w100 import make_temporary_session, session_targets_room, temporary_target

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
        self.temporary_normal: dict | None = None
        self.temporary_room_normals: dict[str, dict] = {}
        self.loaded_from_store = False

    async def async_load(self) -> None:
        stored = await self.store.async_load()
        if stored:
            self.loaded_from_store = True
            self.values.update(stored.get("values", stored))
            self.room_settings = stored.get("room_settings", {})
            self.schedules = stored.get("schedules", {})
            self.temporary_normal = stored.get("temporary_normal")
            self.temporary_room_normals = stored.get("temporary_room_normals", {})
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
        for key in (CONF_MASTER_OFF_ENTITY, CONF_OUTDOOR_SENSOR):
            if key in values:
                self.values[key] = values[key] or None
        if CONF_OUTDOOR_CUTOFF in values:
            self.values[CONF_OUTDOOR_CUTOFF] = float(values[CONF_OUTDOOR_CUTOFF])
        if "w100_max_duration_minutes" in values:
            self.values["w100_max_duration_minutes"] = int(values["w100_max_duration_minutes"])
        if "w100_reset_time" in values:
            self.values["w100_reset_time"] = values["w100_reset_time"]
        if values:
            self.loaded_from_store = True
        await self._async_save()

    async def async_update_room(self, room_id: str, values: dict) -> None:
        allowed = {
            CONF_CONTROL_ENABLED, "office_pilot", CONF_IDLE_TEMPERATURE, CONF_HYSTERESIS,
            CONF_OVERSHOOT_LIMIT, CONF_PREHEAT_MAX_HOURS, CONF_OVERRIDE_TTL,
            CONF_LEARNING_ENABLED, CONF_PRESENCE_TIMEOUT, CONF_UNOCCUPIED_PROFILE,
            CONF_WINDOW_SENSORS, CONF_ROOM_PRESENCE_SENSORS,
            CONF_NORMAL_TEMPERATURE,
            CONF_EXTERNAL_TEMP_INPUT, CONF_EXTERNAL_TEMP_SYNC, CONF_EXTERNAL_TEMP_SOURCE_SELECT,
        }
        current = dict(self.room_settings.get(room_id, {}))
        current.update({key: value for key, value in values.items() if key in allowed})
        self.room_settings[room_id] = current
        self.loaded_from_store = True
        await self._async_save()

    async def async_migrate_device_mapping(self, room_id: str, entry_data: dict) -> dict:
        """Move legacy sensor-sync mapping out of graphical room settings."""
        legacy = self.room_settings.get(room_id, {})
        keys = (
            CONF_EXTERNAL_TEMP_INPUT, CONF_EXTERNAL_TEMP_SYNC,
            CONF_EXTERNAL_TEMP_SOURCE_SELECT, CONF_WINDOW_SENSORS,
            CONF_ROOM_PRESENCE_SENSORS,
        )
        migrated = dict(entry_data)
        changed = False
        for key in keys:
            if key not in migrated and key in legacy:
                migrated[key] = legacy[key]
                changed = True
            if key in legacy:
                legacy.pop(key)
                changed = True
        if changed:
            self.room_settings[room_id] = legacy
            await self._async_save()
        return migrated

    async def async_set_w100_binding(self, entity_id: str | None, room_ids: list[str] | None) -> None:
        """Store the selected W100 setpoint source and the rooms it may update."""
        new_room_ids = list(dict.fromkeys(room_ids or [])) if entity_id else []
        if entity_id != self.values.get("w100_entity") or new_room_ids != self.values.get("w100_room_ids", []):
            self.temporary_normal = None
        self.values["w100_entity"] = entity_id or None
        self.values["w100_room_ids"] = new_room_ids
        self.loaded_from_store = True
        await self._async_save()

    async def async_apply_w100_setpoint(self, entity_id: str, temperature: float) -> bool:
        """Temporarily apply a W100 value as this room’s current target."""
        if entity_id != self.values.get("w100_entity") or not 5 <= temperature <= 30:
            return False
        now = dt_util.now()
        session = make_temporary_session(
            self.temporary_normal,
            entity_id,
            self.values.get("w100_room_ids", []),
            temperature,
            now,
            self.values.get("w100_max_duration_minutes", 120),
            self.values.get("w100_reset_time", "03:30"),
        )
        if session is None:
            return False
        self.temporary_normal = session
        self.loaded_from_store = True
        await self._async_save()
        return True

    async def async_set_room_w100_binding(self, room_id: str, entity_id: str | None) -> None:
        """Store a W100 setpoint source for exactly one room."""
        bindings = dict(self.values.get("w100_room_bindings", {}))
        if bindings.get(room_id) != entity_id:
            self.temporary_room_normals.pop(room_id, None)
        if entity_id:
            bindings[room_id] = entity_id
        else:
            bindings.pop(room_id, None)
            self.temporary_room_normals.pop(room_id, None)
        if self.values.get("w100_entity") == entity_id and entity_id:
            self.temporary_normal = None
        self.values["w100_room_bindings"] = bindings
        self.loaded_from_store = True
        await self._async_save()

    async def async_migrate_legacy_w100(self, room_ids: list[str]) -> None:
        """Convert the old house-wide W100 source into explicit room bindings once."""
        entity_id = self.values.get("w100_entity")
        if not entity_id:
            return
        bindings = dict(self.values.get("w100_room_bindings", {}))
        selected = self.values.get("w100_room_ids", [])
        targets = selected or room_ids
        for room_id in targets:
            bindings.setdefault(room_id, entity_id)
            if self.temporary_normal and session_targets_room(self.temporary_normal, room_id, dt_util.now()):
                self.temporary_room_normals.setdefault(room_id, dict(self.temporary_normal))
        self.values["w100_room_bindings"] = bindings
        self.values["w100_entity"] = None
        self.values["w100_room_ids"] = []
        self.temporary_normal = None
        self.loaded_from_store = True
        await self._async_save()

    async def async_apply_room_w100_setpoint(self, room_id: str, entity_id: str, temperature: float) -> bool:
        """Apply a W100 setpoint as a temporary current target for one room."""
        if self.values.get("w100_room_bindings", {}).get(room_id) != entity_id:
            return False
        now = dt_util.now()
        session = make_temporary_session(
            self.temporary_room_normals.get(room_id), entity_id, [room_id], temperature, now,
            self.values.get("w100_max_duration_minutes", 120),
            self.values.get("w100_reset_time", "03:30"),
        )
        if session is None:
            return False
        self.temporary_room_normals[room_id] = session
        self.loaded_from_store = True
        await self._async_save()
        return True

    async def async_clear_temporary_normal(self, room_id: str | None = None) -> None:
        """End a temporary W100 target; the active schedule profile resumes."""
        if room_id:
            self.temporary_room_normals.pop(room_id, None)
        else:
            self.temporary_normal = None
            self.temporary_room_normals = {}
        await self._async_save()

    async def async_set_household_presence(self, entity_ids: list[str]) -> None:
        """Store the people whose joint absence selects the away profile."""
        self.values[CONF_HOUSEHOLD_PRESENCE] = list(entity_ids)
        self.loaded_from_store = True
        await self._async_save()

    def household_is_away(self) -> bool:
        """Unknown person states never count as proof that the house is empty."""
        entity_ids = self.values.get(CONF_HOUSEHOLD_PRESENCE, [])
        if not entity_ids:
            return False
        states = [self.hass.states.get(entity_id) for entity_id in entity_ids]
        return household_is_away([state.state if state is not None else None for state in states])

    async def async_set_schedule(self, room_id: str, schedule: object) -> None:
        self.schedules[room_id] = validate_schedule(schedule)
        self.loaded_from_store = True
        await self._async_save()

    async def _async_save(self) -> None:
        await self.store.async_save({
            "values": self.values,
            "room_settings": self.room_settings,
            "schedules": self.schedules,
            "temporary_normal": self.temporary_normal,
            "temporary_room_normals": self.temporary_room_normals,
        })

    async def async_set_profile(self, profile: str) -> None:
        if profile in PROFILE_MODES:
            self.values[CONF_PROFILE] = profile
            self.loaded_from_store = True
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
        room_value = self.room_settings.get(room_id, {}).get(key)
        target = float(room_value if room_value is not None else self.values[key])
        temporary_normal = self.temporary_room_normals.get(room_id)
        if not session_targets_room(temporary_normal, room_id, now):
            temporary_normal = self.temporary_normal
        return temporary_target(
            target,
            room_id,
            now,
            self.temporary_room_normals,
            self.temporary_normal,
        )


