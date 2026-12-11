"""Per-room, opt-in actuator switch."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_CONTROL_ENABLED, DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ControlSwitch(hass.data[DOMAIN][entry.entry_id], entry)])


class ControlSwitch(CoordinatorEntity, SwitchEntity):
    _attr_has_entity_name = True
    _attr_name = "Aktive Regelung"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_control_enabled"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}, "name": entry.title, "manufacturer": "Smart Heating Control", "model": "Room controller"}

    @property
    def is_on(self):
        return bool(self.coordinator.options[CONF_CONTROL_ENABLED])

    async def async_turn_on(self, **kwargs):
        self.coordinator.hass.config_entries.async_update_entry(self.entry, options={**self.entry.options, CONF_CONTROL_ENABLED: True})
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs):
        self.coordinator.hass.config_entries.async_update_entry(self.entry, options={**self.entry.options, CONF_CONTROL_ENABLED: False})
        await self.coordinator.async_request_refresh()

