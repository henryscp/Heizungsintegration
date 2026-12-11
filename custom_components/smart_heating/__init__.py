"""Smart Heating Control integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PLATFORMS
from .coordinator import RoomCoordinator
from .profiles import GlobalProfiles
from homeassistant.exceptions import HomeAssistantError


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration from YAML (not supported)."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one isolated room controller."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    profiles = domain_data.get("profiles")
    if profiles is None:
        profiles = GlobalProfiles(hass)
        await profiles.async_load()
        domain_data["profiles"] = profiles
    coordinator = RoomCoordinator(hass, entry, profiles)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    if not hass.data[DOMAIN].get("services_registered"):
        async def set_override(call):
            room_id = call.data.get("room_id")
            target = hass.data[DOMAIN].get(room_id)
            if target is None:
                raise HomeAssistantError("Unknown smart-heating room_id")
            target.set_override(float(call.data["temperature"]), call.data.get("source", "manual"), call.data.get("ttl_minutes"))
            await target.async_request_refresh()

        async def clear_override(call):
            target = hass.data[DOMAIN].get(call.data.get("room_id"))
            if target is None:
                raise HomeAssistantError("Unknown smart-heating room_id")
            target.clear_override()
            await target.async_request_refresh()

        hass.services.async_register(DOMAIN, "set_override", set_override)
        hass.services.async_register(DOMAIN, "clear_override", clear_override)
        hass.data[DOMAIN]["services_registered"] = True
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a room without affecting other entries or entities."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    hass.data[DOMAIN].pop(entry.entry_id, None)
    return True

