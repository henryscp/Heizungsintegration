"""User-facing room climate entity, independent from the selected radiator device."""

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature
from homeassistant.components.climate.const import HVACMode
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([RoomClimate(hass.data[DOMAIN][entry.entry_id], entry)])


class RoomClimate(CoordinatorEntity, ClimateEntity):
    _attr_has_entity_name = True
    _attr_name = "Raumregelung"
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.HEAT]
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_min_temp = 5
    _attr_max_temp = 30
    _attr_target_temperature_step = 0.5

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_room_climate"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}, "name": entry.title, "manufacturer": "Smart Heating Control", "model": "Room controller"}

    @property
    def current_temperature(self):
        return (self.coordinator.data or {}).get("current_temperature")

    @property
    def target_temperature(self):
        return (self.coordinator.data or {}).get("target_temperature", self.coordinator.target_for_profile())

    @property
    def hvac_mode(self):
        return HVACMode.HEAT

    @property
    def hvac_action(self):
        from homeassistant.components.climate import HVACAction
        return HVACAction.HEATING if (self.coordinator.data or {}).get("demand") else HVACAction.IDLE

    async def async_set_temperature(self, **kwargs):
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            self.coordinator.set_override(float(temperature), "manual")
            await self.coordinator.async_request_refresh()

    async def async_set_hvac_mode(self, hvac_mode):
        """The room climate stays in heat mode; disable actuation via the switch."""


