"""Read-only room diagnostics."""

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfTemperature
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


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
        return {"profile": data.get("profile"), "learning_samples": learning.samples, "predicted_overshoot_c": data.get("predicted_overshoot", 0), "override_source": override.source if override else None, "override_expires_at": override.expires_at.isoformat() if override else None}

