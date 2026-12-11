"""Per-room coordinator. The configured climate entity is never guessed."""

from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.helpers.storage import Store

from .algorithm import LearningState, decide, learn, should_preheat
from .const import (
    CONF_CLIMATE_ENTITY, CONF_COMFORT_TEMPERATURE, CONF_CONTROL_ENABLED,
    CONF_HYSTERESIS, CONF_IDLE_TEMPERATURE, CONF_LEARNING_ENABLED,
    CONF_OVERSHOOT_LIMIT, CONF_PROFILE, CONF_ROOM_SENSOR,
    CONF_PREHEAT_MAX_HOURS, CONF_PRESENCE_TIMEOUT, CONF_ROOM_PRESENCE_SENSORS,
    CONF_UNOCCUPIED_PROFILE, CONF_WINDOW_SENSORS, CONF_AWAY_TEMPERATURE,
    CONF_HOUSEHOLD_PRESENCE,
    CONF_ECO_TEMPERATURE, CONF_NORMAL_TEMPERATURE,
    CONF_NIGHT_TEMPERATURE,
    DEFAULTS, DOMAIN, PROFILES,
    UPDATE_INTERVAL,
)
from .override import Override, active_override, make_override
from .schedule import next_transition
from .safety import room_presence_clear, window_blocks_heating


class RoomCoordinator(DataUpdateCoordinator):
    """Owns sensor validation, demand decisions, learning and one room's output."""

    def __init__(self, hass: HomeAssistant, entry, profiles) -> None:
        super().__init__(hass, logger=logging.getLogger(__name__), name=f"{DOMAIN}_{entry.entry_id}", update_interval=UPDATE_INTERVAL)
        self.entry = entry
        self.profiles = profiles
        self.learning = LearningState()
        self.override: Override | None = None
        self.reason = "initializing"
        self.last_applied: float | None = None
        self.store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}_learning")
        self._loaded = False
        self._last_saved_samples = -1
        self._room_unoccupied_since = None
        self._state_listener_cancel = None

    def update_state_listeners(self) -> None:
        """Refresh immediately when an assigned sensor or person changes."""
        entities = {
            self.sensor_entity,
            self.climate_entity,
            *self.options.get(CONF_WINDOW_SENSORS, []),
            *self.options.get(CONF_ROOM_PRESENCE_SENSORS, []),
            *self.profiles.values.get(CONF_HOUSEHOLD_PRESENCE, []),
        }
        if self._state_listener_cancel:
            self._state_listener_cancel()
        self._state_listener_cancel = async_track_state_change_event(
            self.hass, sorted(entities), self._handle_state_change
        )

    def remove_state_listeners(self) -> None:
        """Release state listeners when this room entry is unloaded."""
        if self._state_listener_cancel:
            self._state_listener_cancel()
            self._state_listener_cancel = None

    @callback
    def _handle_state_change(self, event) -> None:
        self.hass.async_create_task(self.async_request_refresh())

    def _room_is_unoccupied(self, now) -> bool:
        entities = self.options.get(CONF_ROOM_PRESENCE_SENSORS, [])
        if not entities:
            self._room_unoccupied_since = None
            return False
        states = [self.hass.states.get(entity_id) for entity_id in entities]
        values = [state.state if state is not None else None for state in states]
        if not room_presence_clear(values):
            self._room_unoccupied_since = None
            return False
        if self._room_unoccupied_since is None:
            self._room_unoccupied_since = now
        timeout = timedelta(minutes=float(self.options[CONF_PRESENCE_TIMEOUT]))
        return now - self._room_unoccupied_since >= timeout

    @property
    def options(self) -> dict:
        profile_values = {
            key: value for key, value in self.profiles.values.items()
            if key.endswith("_temperature")
        }
        return {
            **DEFAULTS,
            **self.entry.data,
            **self.entry.options,
            **profile_values,
            **self.profiles.room_settings.get(self.entry.entry_id, {}),
        }

    @property
    def climate_entity(self) -> str:
        return self.options[CONF_CLIMATE_ENTITY]

    @property
    def sensor_entity(self) -> str:
        return self.options[CONF_ROOM_SENSOR]

    @callback
    def set_profile(self, profile: str) -> None:
        if profile in PROFILES:
            self.profiles.values[CONF_PROFILE] = profile

    @callback
    def set_override(self, temperature: float, source: str = "manual", ttl_minutes: int | None = None) -> None:
        if not 5 <= temperature <= 30:
            raise ValueError("Override temperature must be between 5 and 30 °C")
        ttl = ttl_minutes or self.options["override_ttl_minutes"]
        if not 5 <= ttl <= 1440:
            raise ValueError("Override expiry must be between 5 and 1440 minutes")
        now = dt_util.utcnow()
        current = active_override(self.override, now)
        candidate = make_override(temperature, source, now, timedelta(minutes=ttl))
        if current and current.priority > candidate.priority:
            return
        self.override = candidate
        self.async_update_listeners()

    @callback
    def clear_override(self) -> None:
        self.override = None
        self.async_update_listeners()

    def target_for_profile(self) -> float:
        return self.profiles.target(self.entry.entry_id, dt_util.now())

    @property
    def profile(self) -> str:
        return self.profiles.active_profile(self.entry.entry_id, dt_util.now())

    async def _async_update_data(self) -> dict:
        now = dt_util.utcnow()
        if not self._loaded:
            saved = await self.store.async_load()
            if saved:
                self.learning.warmup_c_per_hour = float(saved.get("warmup_c_per_hour", 1.0))
                self.learning.residual_c = float(saved.get("residual_c", 0.2))
                self.learning.samples = int(saved.get("samples", 0))
            self._loaded = True
        sensor = self.hass.states.get(self.sensor_entity)
        climate = self.hass.states.get(self.climate_entity)
        window_states = [self.hass.states.get(entity_id) for entity_id in self.options.get(CONF_WINDOW_SENSORS, [])]
        window_blocked = window_blocks_heating([
            state.state if state is not None else None for state in window_states
        ])
        household_away = self.profiles.household_is_away()
        room_unoccupied = self._room_is_unoccupied(now)
        try:
            current = float(sensor.state) if sensor and sensor.state not in ("unknown", "unavailable") else None
        except (TypeError, ValueError):
            current = None
        if current is None or not 4 <= current <= 40 or climate is None or climate.state in ("unknown", "unavailable"):
            self.reason = "sensor_or_climate_unavailable"
            if self.options[CONF_CONTROL_ENABLED] and climate is not None and climate.state not in ("unknown", "unavailable"):
                await self._async_apply_target(climate, self.options[CONF_IDLE_TEMPERATURE])
            return {"current_temperature": current, "target_temperature": self.target_for_profile(), "demand": False, "reason": self.reason, "profile": self.profile, "override": active_override(self.override, now), "learning": self.learning, "window_blocked": window_blocked, "household_away": household_away, "room_unoccupied": room_unoccupied}
        if self.options[CONF_LEARNING_ENABLED]:
            learn(self.learning, current, now, bool((self.data or {}).get("demand", False)))
            if self.learning.samples >= 5 and self.learning.samples % 5 == 0 and self.learning.samples != self._last_saved_samples:
                await self.store.async_save({"warmup_c_per_hour": self.learning.warmup_c_per_hour, "residual_c": self.learning.residual_c, "samples": self.learning.samples})
                self._last_saved_samples = self.learning.samples
        target = self.target_for_profile()
        override = active_override(self.override, now)
        self.override = override
        profile = self.profile
        if household_away:
            self.override = None
            override = None
            profile = "away"
            target = float(self.profiles.values[CONF_AWAY_TEMPERATURE])
        if window_blocked:
            demand = False
            predicted = 0.0
            self.reason = "window_open_or_unavailable"
        elif household_away:
            demand = current < target - self.options[CONF_HYSTERESIS]
            predicted = 0.0
            self.reason = "household_away"
        elif override:
            target = override.temperature
            self.reason = f"override_{override.source}"
            demand = current < target - self.options[CONF_HYSTERESIS]
            predicted = 0.0
        else:
            if room_unoccupied and self.profiles.profile == "schedule":
                profile = self.options[CONF_UNOCCUPIED_PROFILE]
                temperature_key = {
                    "normal": CONF_NORMAL_TEMPERATURE,
                    "night": CONF_NIGHT_TEMPERATURE,
                    "comfort": CONF_COMFORT_TEMPERATURE,
                    "eco": CONF_ECO_TEMPERATURE,
                    "away": CONF_AWAY_TEMPERATURE,
                }[profile]
                target = float(self.profiles.values[temperature_key])
            result = decide(current, target, self.options[CONF_HYSTERESIS], self.learning, self.options[CONF_OVERSHOOT_LIMIT])
            predicted = result.predicted_overshoot
            demand, self.reason = result.demand, result.reason
            if room_unoccupied and self.profiles.profile == "schedule":
                self.reason = "room_unoccupied_profile" if demand else "room_unoccupied_profile_idle"
            if not room_unoccupied and self.profiles.profile == "schedule" and not demand:
                schedule = self.profiles.schedules.get(self.entry.entry_id)
                if schedule:
                    transition = next_transition(schedule, dt_util.now())
                    if transition:
                        next_at, next_profile = transition
                        next_target = float(self.profiles.values[f"{next_profile}_temperature"])
                        if next_target > target:
                            seconds_until = (next_at - dt_util.now()).total_seconds()
                            demand = should_preheat(current, next_target, predicted, self.learning.warmup_c_per_hour, seconds_until, self.options[CONF_PREHEAT_MAX_HOURS])
                            if demand:
                                self.reason = "preheating_for_schedule"
        data = {"current_temperature": current, "target_temperature": target, "demand": demand, "reason": self.reason, "profile": profile, "override": override, "learning": self.learning, "predicted_overshoot": predicted, "window_blocked": window_blocked, "household_away": household_away, "room_unoccupied": room_unoccupied}
        if self.options[CONF_CONTROL_ENABLED]:
            await self._async_apply_target(climate, target if demand else self.options[CONF_IDLE_TEMPERATURE])
        return data

    async def _async_apply_target(self, climate, target: float) -> None:
        """Only change the selected climate target; retain its HVAC mode."""
        climate_id = self.climate_entity
        current_target = climate.attributes.get("temperature")
        if current_target is not None:
            try:
                if abs(float(current_target) - target) < 0.05:
                    return
            except (TypeError, ValueError):
                pass
        await self.hass.services.async_call("climate", "set_temperature", {"entity_id": climate_id, "temperature": round(float(target), 1)}, blocking=True)
        self.last_applied = float(target)

