"""Global room profile selector."""

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, PROFILE_MODES


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ProfileSelect(hass.data[DOMAIN][entry.entry_id], entry)])


class ProfileSelect(CoordinatorEntity, SelectEntity):
    _attr_has_entity_name = True
    _attr_name = "Heizprofil"
    _attr_options = list(PROFILE_MODES)

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_profile"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}, "name": entry.title, "manufacturer": "Smart Heating Control", "model": "Room controller"}

    @property
    def current_option(self):
        return self.coordinator.profiles.profile

    @property
    def extra_state_attributes(self):
        return {"smart_heating_global_profile": True, "profile_temperatures": self.coordinator.profiles.values, "global_safety_settings": {key: self.coordinator.profiles.values.get(key) for key in ("master_off_entity", "outdoor_temperature_sensor", "outdoor_heating_cutoff", "w100_max_duration_minutes", "w100_reset_time")}}

    async def async_select_option(self, option):
        await self.coordinator.profiles.async_set_profile(option)
        rooms = self.coordinator.hass.data[DOMAIN]
        awaitables = []
        for room_id, coordinator in rooms.items():
            if not hasattr(coordinator, "set_profile"):
                continue
            coordinator.set_profile(option)
            awaitables.append(coordinator.async_request_refresh())
        if awaitables:
            import asyncio
            await asyncio.gather(*awaitables)

