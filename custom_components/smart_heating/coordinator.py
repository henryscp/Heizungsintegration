"""Per-room coordinator. The configured climate entity is never guessed."""

from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.helpers.storage import Store

from .algorithm import LearningState, actuator_target, decide, learn, should_preheat
from .const import (
    CONF_CLIMATE_ENTITY, CONF_COMFORT_TEMPERATURE, CONF_CONTROL_ENABLED,
    CONF_HYSTERESIS, CONF_IDLE_TEMPERATURE, CONF_LEARNING_ENABLED,
    CONF_OVERSHOOT_LIMIT, CONF_PROFILE, CONF_ROOM_SENSOR,
    CONF_PREHEAT_MAX_HOURS, CONF_PRESENCE_TIMEOUT, CONF_ROOM_PRESENCE_SENSORS,
    CONF_UNOCCUPIED_PROFILE, CONF_WINDOW_SENSORS, CONF_AWAY_TEMPERATURE,
    CONF_HOUSEHOLD_PRESENCE,
    CONF_MASTER_OFF_ENTITY, CONF_OUTDOOR_SENSOR, CONF_OUTDOOR_CUTOFF,
    CONF_EXTERNAL_TEMP_INPUT, CONF_EXTERNAL_TEMP_SYNC,
    CONF_EXTERNAL_TEMP_SOURCE_SELECT,
    CONF_EXTERNAL_HEATING_REQUEST, CONF_EXTERNAL_HEATING_TARGET,
    CONF_ECO_TEMPERATURE, CONF_NORMAL_TEMPERATURE,
    CONF_NIGHT_TEMPERATURE,
    DEFAULTS, DOMAIN, PROFILES,
    UPDATE_INTERVAL,
)
from .override import Override, active_override, make_override
from .schedule import next_transition
from .safety import master_off_blocks, outdoor_temperature_blocks, room_presence_clear, window_blocks_heating
from .w100 import session_targets_room
from .temperature_sync import prepare_temperature_sync, supports_external_temperature_source
from .external_request import active_external_target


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
        self.external_temperature_sync_status = "disabled"
        self._last_source_select_attempt: tuple[str, object] | None = None
        self.valve_protection_active = False

    def update_state_listeners(self) -> None:
        """Refresh immediately when an assigned sensor or person changes."""
        entities = {
            self.sensor_entity,
            self.climate_entity,
            *self.options.get(CONF_WINDOW_SENSORS, []),
            *self.options.get(CONF_ROOM_PRESENCE_SENSORS, []),
            *self.profiles.values.get(CONF_HOUSEHOLD_PRESENCE, []),
            *[entity for entity in (self.profiles.values.get(CONF_MASTER_OFF_ENTITY), self.profiles.values.get(CONF_OUTDOOR_SENSOR)) if entity],
            *[entity for entity in (self.options.get(CONF_EXTERNAL_TEMP_INPUT), self.options.get(CONF_EXTERNAL_TEMP_SOURCE_SELECT)) if entity],
            *[entity for entity in (self.options.get(CONF_EXTERNAL_HEATING_REQUEST), self.options.get(CONF_EXTERNAL_HEATING_TARGET)) if entity],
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
        if event.data.get("entity_id") == self.climate_entity:
            old_state = event.data.get("old_state")
            new_state = event.data.get("new_state")
            old_target = old_state.attributes.get("temperature") if old_state else None
            new_target = new_state.attributes.get("temperature") if new_state else None
            if old_target != new_target and not self.valve_protection_active and self.options[CONF_CONTROL_ENABLED] and self.last_applied is not None:
                try:
                    requested_target = float(new_target)
                except (TypeError, ValueError):
                    requested_target = None
                if requested_target is not None and 5 <= requested_target <= 30 and abs(requested_target - self.last_applied) > 0.05:
                    # The climate state does not expose a reliable human-vs-automation
                    # source, so retain it as an external thermostat override.
                    try:
                        self.set_override(requested_target, "thermostat")
                    except ValueError:
                        pass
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
                self.learning.warmup_samples = int(saved.get("warmup_samples", 0))
                self.learning.residual_samples = int(saved.get("residual_samples", 0))
                self.learning.rejected_samples = int(saved.get("rejected_samples", 0))
                self._last_saved_samples = self.learning.samples
            self._loaded = True
        sensor = self.hass.states.get(self.sensor_entity)
        climate = self.hass.states.get(self.climate_entity)
        window_states = [self.hass.states.get(entity_id) for entity_id in self.options.get(CONF_WINDOW_SENSORS, [])]
        window_blocked = window_blocks_heating([
            state.state if state is not None else None for state in window_states
        ])
        household_away = self.profiles.household_is_away()
        master_entity = self.profiles.values.get(CONF_MASTER_OFF_ENTITY)
        master_state = self.hass.states.get(master_entity) if master_entity else None
        # The single master switch now has a fixed polarity: on = heating enabled.
        master_blocked = bool(master_entity) and master_off_blocks(master_state.state if master_state else None)
        outdoor_entity = self.profiles.values.get(CONF_OUTDOOR_SENSOR)
        outdoor_state = self.hass.states.get(outdoor_entity) if outdoor_entity else None
        outdoor_blocked = bool(outdoor_entity) and outdoor_temperature_blocks(
            outdoor_state.state if outdoor_state else None,
            float(self.profiles.values.get(CONF_OUTDOOR_CUTOFF, 18.0)),
            outdoor_state.attributes.get("unit_of_measurement") if outdoor_state else None,
        )
        room_unoccupied = self._room_is_unoccupied(now)
        override = active_override(self.override, now)
        self.override = override
        if household_away:
            self.override = None
            override = None
        try:
            current = float(sensor.state) if sensor and sensor.state not in ("unknown", "unavailable") else None
        except (TypeError, ValueError):
            current = None
        if not self.options.get(CONF_EXTERNAL_TEMP_SYNC, False):
            self.external_temperature_sync_status = "disabled"
        elif current is None or not 4 <= current <= 40:
            self.external_temperature_sync_status = "sensor_unavailable"
        elif master_blocked or outdoor_blocked:
            self.external_temperature_sync_status = "safety_paused"
        else:
            await self._async_sync_external_temperature(sensor)
        if current is None or not 4 <= current <= 40 or climate is None or climate.state in ("unknown", "unavailable"):
            self.learning.reset_anchor()
            self.reason = "sensor_or_climate_unavailable"
            if self.options[CONF_CONTROL_ENABLED] and climate is not None and climate.state not in ("unknown", "unavailable"):
                fallback_target = actuator_target(
                    self.options[CONF_IDLE_TEMPERATURE],
                    self.options[CONF_IDLE_TEMPERATURE],
                    safety_blocked=True,
                    master_blocked=master_blocked,
                    thermostat_off=climate.state == "off",
                )
                if fallback_target is not None:
                    await self._async_apply_target(climate, fallback_target)
            return {"current_temperature": current, "target_temperature": self.target_for_profile(), "demand": False, "reason": self.reason, "profile": self.profile, "override": active_override(self.override, now), "learning": self.learning, "window_blocked": window_blocked, "household_away": household_away, "room_unoccupied": room_unoccupied, "external_temperature_sync_status": self.external_temperature_sync_status}
        w100_manual = session_targets_room(
            self.profiles.temporary_room_normals.get(self.entry.entry_id), self.entry.entry_id, dt_util.now()
        ) or session_targets_room(
            self.profiles.temporary_normal, self.entry.entry_id, dt_util.now()
        )
        external_request_entity = self.options.get(CONF_EXTERNAL_HEATING_REQUEST)
        external_target_entity = self.options.get(CONF_EXTERNAL_HEATING_TARGET)
        external_request_state = self.hass.states.get(external_request_entity) if external_request_entity else None
        external_target_state = self.hass.states.get(external_target_entity) if external_target_entity else None
        external_target = active_external_target(
            external_request_state.state if external_request_state else None,
            external_target_state.state if external_target_state else None,
            external_target_state.attributes.get("unit_of_measurement") if external_target_state else None,
        )
        external_request_status = "not_configured"
        if external_request_entity and external_target_entity:
            if external_request_state is None or external_request_state.state in ("unknown", "unavailable"):
                external_request_status = "signal_unavailable"
            elif external_request_state.state != "on":
                external_request_status = "inactive"
            elif external_target is None:
                external_request_status = "target_unavailable_or_invalid"
            else:
                external_request_status = "active"
        learn(
            self.learning,
            current,
            now,
            bool((self.data or {}).get("demand", False)),
            eligible=bool(
                self.options[CONF_LEARNING_ENABLED]
                and self.options[CONF_CONTROL_ENABLED]
                and not self.valve_protection_active
                and not window_blocked
                and not master_blocked
                and not outdoor_blocked
                and not household_away
                and override is None
                and not w100_manual
            ),
        )
        if self.learning.samples >= 5 and self.learning.samples % 5 == 0 and self.learning.samples != self._last_saved_samples:
            await self.store.async_save({
                "warmup_c_per_hour": self.learning.warmup_c_per_hour,
                "residual_c": self.learning.residual_c,
                "samples": self.learning.samples,
                "warmup_samples": self.learning.warmup_samples,
                "residual_samples": self.learning.residual_samples,
                "rejected_samples": self.learning.rejected_samples,
            })
            self._last_saved_samples = self.learning.samples
        target = self.target_for_profile()
        profile = self.profile
        if household_away:
            profile = "away"
            target = float(self.profiles.values[CONF_AWAY_TEMPERATURE])
        if master_blocked:
            demand = False
            predicted = 0.0
            self.reason = "master_heating_disabled"
        elif window_blocked:
            demand = False
            predicted = 0.0
            self.reason = "window_open_or_unavailable"
        elif outdoor_blocked:
            demand = False
            predicted = 0.0
            self.reason = "outdoor_temperature_lock"
        elif household_away:
            demand = current < target - self.options[CONF_HYSTERESIS]
            predicted = 0.0
            self.reason = "household_away"
        elif override:
            target = override.temperature
            self.reason = f"override_{override.source}"
            demand = current < target - self.options[CONF_HYSTERESIS]
            predicted = 0.0
        elif w100_manual:
            self.reason = "override_w100"
            demand = current < target - self.options[CONF_HYSTERESIS]
            predicted = 0.0
        elif external_target is not None:
            target = external_target
            self.reason = "external_heating_request"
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
                            demand = self.learning.warmup_ready and should_preheat(current, next_target, predicted, self.learning.warmup_c_per_hour, seconds_until, self.options[CONF_PREHEAT_MAX_HOURS])
                            if demand:
                                self.reason = "preheating_for_schedule"
        data = {"current_temperature": current, "target_temperature": target, "demand": demand, "reason": self.reason, "profile": profile, "override": override, "learning": self.learning, "predicted_overshoot": predicted, "window_blocked": window_blocked, "household_away": household_away, "room_unoccupied": room_unoccupied, "master_blocked": master_blocked, "outdoor_blocked": outdoor_blocked, "outdoor_temperature": outdoor_state.state if outdoor_state else None, "external_temperature_sync_status": self.external_temperature_sync_status, "w100_manual": w100_manual, "external_heating_request_status": external_request_status, "external_heating_request_active": external_request_status == "active", "external_heating_target": external_target}
        if self.options[CONF_CONTROL_ENABLED]:
            applied_target = actuator_target(
                target,
                self.options[CONF_IDLE_TEMPERATURE],
                safety_blocked=window_blocked or outdoor_blocked,
                master_blocked=master_blocked,
                thermostat_off=climate.state == "off",
            )
            if applied_target is not None:
                await self._async_apply_target(climate, applied_target)
        return data

    async def _async_sync_external_temperature(self, sensor) -> None:
        """Synchronize only to the explicitly selected °C input for this room."""
        target_entity = self.options.get(CONF_EXTERNAL_TEMP_INPUT)
        if not target_entity:
            self.external_temperature_sync_status = "target_not_configured"
            return
        target = self.hass.states.get(target_entity)
        status, value = prepare_temperature_sync(sensor, target)
        if status not in ("ready", "already_current") or value is None:
            self.external_temperature_sync_status = status
            return
        source_status = await self._async_select_external_temperature_source()
        if status == "already_current":
            self.external_temperature_sync_status = f"{source_status}_already_current"
            return
        domain = target_entity.split(".", 1)[0]
        service = "set_value"
        try:
            await self.hass.services.async_call(
                domain,
                service,
                {"entity_id": target_entity, "value": value},
                blocking=True,
            )
            self.external_temperature_sync_status = "source_unconfigured_synchronized" if source_status == "unconfigured" else f"{source_status}_synchronized"
        except Exception:
            self.external_temperature_sync_status = "write_failed"
            logging.getLogger(__name__).exception("Failed to synchronize the external temperature for %s", self.entry.title)

    async def _async_select_external_temperature_source(self) -> str:
        """Set a configured device selector to its supported external mode once per retry window."""
        entity_id = self.options.get(CONF_EXTERNAL_TEMP_SOURCE_SELECT)
        if not entity_id:
            registry = er.async_get(self.hass)
            thermostat = registry.async_get(self.climate_entity)
            if thermostat and thermostat.device_id:
                for registered in registry.entities.values():
                    if registered.device_id != thermostat.device_id or not registered.entity_id.startswith("select."):
                        continue
                    candidate = self.hass.states.get(registered.entity_id)
                    if candidate and supports_external_temperature_source(
                        registered.entity_id,
                        candidate.attributes.get("options", []),
                        candidate.attributes.get("friendly_name", ""),
                    ):
                        entity_id = registered.entity_id
                        break
        if not entity_id:
            return "source_not_found"
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return "source_select_unavailable"
        options = state.attributes.get("options", [])
        if not supports_external_temperature_source(
            entity_id, options, state.attributes.get("friendly_name", "")
        ):
            return "source_option_unsupported"
        desired = "remote_temperature" if "remote_temperature" in options else "external" if "external" in options else None
        if desired is None:
            return "source_option_unsupported"
        if state.state == desired:
            self._last_source_select_attempt = None
            return "source_ready"
        now = dt_util.utcnow()
        attempted_entity, attempted_at = self._last_source_select_attempt or (None, None)
        if attempted_entity == entity_id and attempted_at is not None and (now - attempted_at).total_seconds() < 900:
            return "source_switch_pending"
        self._last_source_select_attempt = (entity_id, now)
        try:
            await self.hass.services.async_call(
                "select",
                "select_option",
                {"entity_id": entity_id, "option": desired},
                blocking=True,
            )
            return "source_selected"
        except Exception:
            logging.getLogger(__name__).exception("Could not select the external temperature source for %s", self.entry.title)
            return "source_select_failed"

    async def _async_apply_target(self, climate, target: float) -> None:
        """Only change the selected climate target; retain its HVAC mode."""
        if self.valve_protection_active:
            return
        climate_id = self.climate_entity
        applied_target = round(float(target), 1)
        current_target = climate.attributes.get("temperature")
        if current_target is not None:
            try:
                if abs(float(current_target) - applied_target) < 0.05:
                    self.last_applied = applied_target
                    return
            except (TypeError, ValueError):
                pass
        previous_applied = self.last_applied
        self.last_applied = applied_target
        try:
            await self.hass.services.async_call("climate", "set_temperature", {"entity_id": climate_id, "temperature": applied_target}, blocking=True)
        except Exception:
            self.last_applied = previous_applied
            raise

