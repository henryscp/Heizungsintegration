"""Per-room coordinator. The configured climate entity is never guessed."""

from datetime import datetime, timedelta
import logging

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.helpers.storage import Store

from .algorithm import LearningState, decide, learn, should_preheat
from .const import (
    CONF_CLIMATE_ENTITY, CONF_COMFORT_TEMPERATURE, CONF_CONTROL_ENABLED,
    CONF_HYSTERESIS, CONF_IDLE_TEMPERATURE, CONF_LEARNING_ENABLED,
    CONF_OVERSHOOT_LIMIT, CONF_PROFILE, CONF_ROOM_SENSOR, CONF_SCHEDULE,
    CONF_PREHEAT_MAX_HOURS, DEFAULTS, DOMAIN, PROFILES,
    UPDATE_INTERVAL,
)
from .override import Override, active_override, make_override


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

    @property
    def options(self) -> dict:
        return {**DEFAULTS, **self.entry.data, **self.entry.options}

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
        return self.profiles.target()

    @property
    def profile(self) -> str:
        return self.profiles.profile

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
        try:
            current = float(sensor.state) if sensor and sensor.state not in ("unknown", "unavailable") else None
        except (TypeError, ValueError):
            current = None
        if current is None or not 4 <= current <= 40 or climate is None or climate.state in ("unknown", "unavailable"):
            self.reason = "sensor_or_climate_unavailable"
            if self.options[CONF_CONTROL_ENABLED] and climate is not None and climate.state not in ("unknown", "unavailable"):
                await self._async_apply_target(climate, self.options[CONF_IDLE_TEMPERATURE])
            return {"current_temperature": current, "target_temperature": self.target_for_profile(), "demand": False, "reason": self.reason, "profile": self.profile, "override": active_override(self.override, now), "learning": self.learning}
        if self.options[CONF_LEARNING_ENABLED]:
            learn(self.learning, current, now, bool((self.data or {}).get("demand", False)))
            if self.learning.samples >= 5 and self.learning.samples % 5 == 0 and self.learning.samples != self._last_saved_samples:
                await self.store.async_save({"warmup_c_per_hour": self.learning.warmup_c_per_hour, "residual_c": self.learning.residual_c, "samples": self.learning.samples})
                self._last_saved_samples = self.learning.samples
        target = self.target_for_profile()
        override = active_override(self.override, now)
        self.override = override
        profile = self.profile
        if override:
            target = override.temperature
            self.reason = f"override_{override.source}"
            demand = current < target - self.options[CONF_HYSTERESIS]
            predicted = 0.0
        else:
            schedule = self.options.get(CONF_SCHEDULE)
            if schedule:
                schedule_state = self.hass.states.get(schedule)
                if not schedule_state or schedule_state.state in ("unknown", "unavailable"):
                    self.reason = "schedule_unavailable"
                    demand = False
                    predicted = 0.0
                else:
                    result = decide(current, target, self.options[CONF_HYSTERESIS], self.learning, self.options[CONF_OVERSHOOT_LIMIT])
                    predicted = result.predicted_overshoot
                    demand = result.demand and schedule_state.state == "on"
                    self.reason = result.reason if schedule_state.state == "on" else "schedule_off"
                    if schedule_state.state == "off":
                        raw_next_event = schedule_state.attributes.get("next_event")
                        next_event = raw_next_event if isinstance(raw_next_event, datetime) else dt_util.parse_datetime(raw_next_event)
                        if next_event is not None:
                            seconds_until = (dt_util.as_utc(next_event) - now).total_seconds()
                            demand = should_preheat(current, target, predicted, self.learning.warmup_c_per_hour, seconds_until, self.options[CONF_PREHEAT_MAX_HOURS])
                            if demand:
                                self.reason = "preheating_for_schedule"
            else:
                result = decide(current, target, self.options[CONF_HYSTERESIS], self.learning, self.options[CONF_OVERSHOOT_LIMIT])
                demand, predicted, self.reason = result.demand, result.predicted_overshoot, result.reason
        data = {"current_temperature": current, "target_temperature": target, "demand": demand, "reason": self.reason, "profile": profile, "override": override, "learning": self.learning, "predicted_overshoot": predicted}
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

