"""Read-only room diagnostics."""

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfTemperature
from homeassistant.util import dt as dt_util
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_HOUSEHOLD_PRESENCE, DOMAIN
from .schedule import default_schedule
from .w100 import session_targets_room


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        RoomDiagnostic(coordinator, entry, "current_temperature", "Raumtemperatur", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE),
        RoomDiagnostic(coordinator, entry, "target_temperature", "Raumziel", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE),
        RoomDiagnostic(coordinator, entry, "warmup_rate", "Aufwärmrate", "°C/h"),
        RoomDiagnostic(coordinator, entry, "residual_heat", "Nachwärme", UnitOfTemperature.CELSIUS),
        RoomDiagnostic(coordinator, entry, "demand", "Heizbedarf", None),
        RoomDiagnostic(coordinator, entry, "decision", "Reglerentscheidung", None),
    ])


class RoomDiagnostic(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry, key, name, unit, device_class=None):
        super().__init__(coordinator)
        self.key = key
        self.entry = entry
        self._attr_name = name
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}, "name": entry.title, "manufacturer": "Smart Heating Control", "model": "Room controller"}
        if key in ("demand", "decision"):
            self._attr_state_class = None

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        if self.key == "warmup_rate":
            return round(data.get("learning", self.coordinator.learning).warmup_c_per_hour, 2)
        if self.key == "residual_heat":
            return round(data.get("learning", self.coordinator.learning).residual_c, 2)
        if self.key == "demand":
            return data.get("demand", False)
        if self.key == "decision":
            return data.get("reason", "initializing")
        return data.get(self.key)

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data or {}
        learning = data.get("learning", self.coordinator.learning)
        override = data.get("override")
        profiles = self.coordinator.profiles
        climate_state = self.coordinator.hass.states.get(self.coordinator.climate_entity)
        room_sensor_state = self.coordinator.hass.states.get(self.coordinator.sensor_entity)
        thermostat_temperature = None
        sensor_difference = None
        try:
            if climate_state is not None:
                thermostat_temperature = float(climate_state.attributes.get("current_temperature"))
            room_temperature = float(data.get("current_temperature"))
            thermostat_unit = str(self.coordinator.hass.config.units.temperature_unit)
            sensor_unit = room_sensor_state.attributes.get("unit_of_measurement") if room_sensor_state else None
            if thermostat_temperature is not None and thermostat_unit == "°C" and sensor_unit in ("°C", "C", "℃"):
                sensor_difference = round(room_temperature - thermostat_temperature, 2)
        except (TypeError, ValueError):
            thermostat_temperature = None
            sensor_difference = None
        w100_session = profiles.temporary_room_normals.get(self.entry.entry_id) or profiles.temporary_normal
        w100_active = (
            bool(data["w100_manual"])
            if "w100_manual" in data
            else session_targets_room(w100_session, self.entry.entry_id, dt_util.now())
        )
        return {
            "smart_heating_room_id": self.entry.entry_id,
            "smart_heating_metric": self.key,
            "room_name": self.entry.title,
            "room_sensor_entity": self.coordinator.sensor_entity,
            "climate_entity": self.coordinator.climate_entity,
            "thermostat_local_temperature": thermostat_temperature,
            "external_sensor_minus_thermostat_c": sensor_difference,
            "office_pilot": self.coordinator.options.get("office_pilot", False),
            "control_enabled": self.coordinator.options.get("control_enabled", False),
            "profile": data.get("profile", self.coordinator.profile),
            "profile_mode": profiles.profile,
            "profile_temperatures": {
                key: value for key, value in profiles.values.items()
                if key.endswith("_temperature") and key != "idle_temperature"
            },
            "room_settings": profiles.room_settings.get(self.entry.entry_id, {}),
            "valve_protection_active": self.coordinator.valve_protection_active,
            "external_temperature_sync_status": data.get("external_temperature_sync_status", self.coordinator.external_temperature_sync_status),
            "w100_binding": {
                "entity_id": (w100_entity_id := self.coordinator.options.get("w100_setpoint_entity")),
                "room_ids": [
                    room_id
                    for room_id, entity_id in profiles.values.get("w100_room_bindings", {}).items()
                    if entity_id == w100_entity_id
                ] if w100_entity_id else [],
            },
            "temporary_normal": w100_session,
            "temporary_target": w100_session,
            "w100_active": w100_active,
            "weekly_schedule": profiles.schedules.get(self.entry.entry_id, default_schedule()),
            "learning_samples": learning.samples,
            "learning_warmup_samples": learning.warmup_samples,
            "learning_residual_samples": learning.residual_samples,
            "learning_rejected_samples": learning.rejected_samples,
            "learning_warmup_quality": learning.warmup_quality,
            "learning_residual_quality": learning.residual_quality,
            "learning_enabled": self.coordinator.options.get("learning_enabled", True),
            "learning_actively_observing": self.coordinator.options.get("learning_enabled", True) and self.coordinator.options.get("control_enabled", False),
            "predicted_overshoot_c": data.get("predicted_overshoot", 0),
            "override_source": override.source if override else ("w100" if w100_active else "external" if data.get("external_heating_request_active") else None),
            "override_expires_at": (
                override.expires_at.isoformat()
                if override
                else w100_session.get("expires_at") if w100_active and w100_session else None
            ),
            "window_blocked": data.get("window_blocked", False),
            "window_sensors": self.coordinator.options.get("window_sensors", []),
            "household_away": data.get("household_away", False),
            "household_presence_entities": profiles.values.get(CONF_HOUSEHOLD_PRESENCE, []),
            "master_heating_blocked": data.get("master_blocked", False),
            "outdoor_heating_blocked": data.get("outdoor_blocked", False),
            "outdoor_temperature": data.get("outdoor_temperature"),
            "room_unoccupied": data.get("room_unoccupied", False),
            "room_presence_sensors": self.coordinator.options.get("room_presence_sensors", []),
            "external_heating_request_entity": self.coordinator.options.get("external_heating_request_entity"),
            "external_heating_target_entity": self.coordinator.options.get("external_heating_target_entity"),
            "external_heating_request_status": data.get("external_heating_request_status", "not_configured"),
            "external_heating_request_active": data.get("external_heating_request_active", False),
            "external_heating_target": data.get("external_heating_target"),
        }

