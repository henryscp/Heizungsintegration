"""Smart Heating Control integration."""

import json
from pathlib import Path

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_AWAY_TEMPERATURE,
    CONF_COMFORT_TEMPERATURE,
    CONF_CONTROL_ENABLED,
    CONF_ECO_TEMPERATURE,
    CONF_HYSTERESIS,
    CONF_IDLE_TEMPERATURE,
    CONF_HOUSEHOLD_PRESENCE,
    CONF_LEARNING_ENABLED,
    CONF_NIGHT_TEMPERATURE,
    CONF_NORMAL_TEMPERATURE,
    CONF_OVERRIDE_TTL,
    CONF_OVERSHOOT_LIMIT,
    CONF_PREHEAT_MAX_HOURS,
    CONF_PRESENCE_TIMEOUT,
    CONF_ROOM_PRESENCE_SENSORS,
    CONF_UNOCCUPIED_PROFILE,
    CONF_WINDOW_SENSORS,
    DOMAIN,
    PLATFORMS,
    PROFILE_MODES,
)
from .coordinator import RoomCoordinator
from .profiles import GlobalProfiles


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration from YAML (not supported)."""
    return True


async def _async_register_panel(hass: HomeAssistant) -> None:
    """Expose the integration's own UI in the Home Assistant sidebar."""
    domain_data = hass.data[DOMAIN]
    if domain_data.get("panel_registered"):
        return
    if not domain_data.get("panel_assets_registered"):
        panel_file = Path(__file__).parent / "www" / "panel.js"
        card_file = Path(__file__).parent / "www" / "smart-heating-card.js"
        await hass.http.async_register_static_paths([
            StaticPathConfig("/smart-heating/panel.js", str(panel_file), cache_headers=False),
            StaticPathConfig("/smart-heating/smart-heating-card.js", str(card_file), cache_headers=False),
        ])
        domain_data["panel_assets_registered"] = True
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path="smart-heating",
        webcomponent_name="smart-heating-panel",
        module_url="/smart-heating/panel.js",
        sidebar_title="Heizung",
        sidebar_icon="mdi:radiator",
        require_admin=False,
        config={},
    )
    domain_data["panel_registered"] = True


def _validate_numbers(values: dict) -> dict:
    """Reject invalid settings before they reach the control loop."""
    ranges = {
        "normal_temperature": (5, 30), "night_temperature": (5, 30),
        "comfort_temperature": (5, 30), "eco_temperature": (5, 30),
        "away_temperature": (5, 30), "idle_temperature": (5, 25),
        "hysteresis": (0.1, 2), "overshoot_limit": (0, 2),
        "preheat_max_hours": (0, 4), "override_ttl_minutes": (5, 1440),
        CONF_PRESENCE_TIMEOUT: (1, 240),
    }
    result = {}
    for key, raw in values.items():
        if key == "learning_enabled":
            if not isinstance(raw, bool):
                raise HomeAssistantError("learning_enabled must be true or false")
            result[key] = raw
        elif key in ranges:
            if isinstance(raw, bool):
                raise HomeAssistantError(f"{key} must be a number")
            try:
                value = float(raw)
            except (TypeError, ValueError) as err:
                raise HomeAssistantError(f"{key} must be a number") from err
            low, high = ranges[key]
            if not low <= value <= high:
                raise HomeAssistantError(f"{key} must be between {low} and {high}")
            result[key] = value
    return result


def _validate_entity_ids(raw: object, domain: str, label: str) -> list[str]:
    """Accept only explicit entity selections from the requested HA domain."""
    if not isinstance(raw, list) or len(raw) > 20:
        raise HomeAssistantError(f"{label} must be a list of at most 20 entity IDs")
    if any(not isinstance(entity_id, str) or not entity_id.startswith(f"{domain}.") for entity_id in raw):
        raise HomeAssistantError(f"{label} must contain only {domain} entities")
    return list(dict.fromkeys(raw))


async def _async_register_services(hass: HomeAssistant) -> None:
    """Register panel and temporary override actions once per HA runtime."""
    domain_data = hass.data[DOMAIN]
    if domain_data.get("services_registered"):
        return

    def manager():
        return hass.data[DOMAIN]["profiles"]

    async def refresh_rooms():
        for room_id, coordinator in tuple(hass.data[DOMAIN].items()):
            if hasattr(coordinator, "async_request_refresh"):
                coordinator.update_state_listeners()
                await coordinator.async_request_refresh()

    async def set_profile(call: ServiceCall) -> None:
        profile = call.data["profile"]
        if profile not in PROFILE_MODES:
            raise HomeAssistantError("Unknown heating profile")
        await manager().async_set_profile(profile)
        await refresh_rooms()

    async def set_global_settings(call: ServiceCall) -> None:
        values = _validate_numbers(call.data)
        await manager().async_update(values)
        await refresh_rooms()

    async def set_household_presence(call: ServiceCall) -> None:
        entities = _validate_entity_ids(call.data["entity_ids"], "person", CONF_HOUSEHOLD_PRESENCE)
        await manager().async_set_household_presence(entities)
        await refresh_rooms()

    async def set_room_settings(call: ServiceCall) -> None:
        room_id = call.data["room_id"]
        target = hass.data[DOMAIN].get(room_id)
        if target is None or not hasattr(target, "async_request_refresh"):
            raise HomeAssistantError("Unknown heating room")
        try:
            raw = json.loads(call.data["settings_json"])
        except (json.JSONDecodeError, TypeError) as err:
            raise HomeAssistantError("Room settings are not valid JSON") from err
        if not isinstance(raw, dict):
            raise HomeAssistantError("Room settings must be an object")
        room_values = _validate_numbers(raw)
        for key in ("control_enabled", "office_pilot"):
            if key in raw:
                if not isinstance(raw[key], bool):
                    raise HomeAssistantError(f"{key} must be true or false")
                room_values[key] = raw[key]
        for key in (CONF_WINDOW_SENSORS, CONF_ROOM_PRESENCE_SENSORS):
            if key in raw:
                room_values[key] = _validate_entity_ids(raw[key], "binary_sensor", key)
        if CONF_UNOCCUPIED_PROFILE in raw:
            profile = raw[CONF_UNOCCUPIED_PROFILE]
            if profile not in ("normal", "night", "comfort", "eco", "away"):
                raise HomeAssistantError("Unknown profile for an unoccupied room")
            room_values[CONF_UNOCCUPIED_PROFILE] = profile
        await manager().async_update_room(room_id, room_values)
        await refresh_rooms()

    async def set_room_schedule(call: ServiceCall) -> None:
        room_id = call.data["room_id"]
        target = hass.data[DOMAIN].get(room_id)
        if target is None or not hasattr(target, "async_request_refresh"):
            raise HomeAssistantError("Unknown heating room")
        try:
            schedule = json.loads(call.data["schedule_json"])
            await manager().async_set_schedule(room_id, schedule)
        except (json.JSONDecodeError, ValueError) as err:
            raise HomeAssistantError(f"Invalid weekly schedule: {err}") from err
        await refresh_rooms()

    async def set_override(call: ServiceCall) -> None:
        target = hass.data[DOMAIN].get(call.data.get("room_id"))
        if target is None or not hasattr(target, "set_override"):
            raise HomeAssistantError("Unknown smart-heating room")
        target.set_override(float(call.data["temperature"]), call.data.get("source", "manual"), call.data.get("ttl_minutes"))
        await target.async_request_refresh()

    async def clear_override(call: ServiceCall) -> None:
        target = hass.data[DOMAIN].get(call.data.get("room_id"))
        if target is None or not hasattr(target, "clear_override"):
            raise HomeAssistantError("Unknown smart-heating room")
        target.clear_override()
        await target.async_request_refresh()

    hass.services.async_register(DOMAIN, "set_profile", set_profile, schema=vol.Schema({vol.Required("profile"): str}))
    hass.services.async_register(DOMAIN, "set_global_settings", set_global_settings, schema=vol.Schema({vol.Extra: vol.Any(float, int, str, bool)}))
    hass.services.async_register(DOMAIN, "set_household_presence", set_household_presence, schema=vol.Schema({vol.Required("entity_ids"): [str]}))
    hass.services.async_register(DOMAIN, "set_room_settings", set_room_settings, schema=vol.Schema({vol.Required("room_id"): str, vol.Required("settings_json"): str}))
    hass.services.async_register(DOMAIN, "set_room_schedule", set_room_schedule, schema=vol.Schema({vol.Required("room_id"): str, vol.Required("schedule_json"): str}))
    hass.services.async_register(DOMAIN, "set_override", set_override)
    hass.services.async_register(DOMAIN, "clear_override", clear_override)
    domain_data["services_registered"] = True


async def async_setup_entry(hass: HomeAssistant, entry: config_entries.ConfigEntry) -> bool:
    """Set up one isolated room controller and the graphical panel."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    profiles = domain_data.get("profiles")
    if profiles is None:
        profiles = GlobalProfiles(hass)
        await profiles.async_load()
        domain_data["profiles"] = profiles
    entry_values = {**entry.data, **entry.options}
    if not profiles.loaded_from_store:
        legacy_profiles = {
            key: entry_values[key]
            for key in (
                CONF_NORMAL_TEMPERATURE,
                CONF_NIGHT_TEMPERATURE,
                CONF_COMFORT_TEMPERATURE,
                CONF_ECO_TEMPERATURE,
                CONF_AWAY_TEMPERATURE,
            )
            if key in entry_values
        }
        if legacy_profiles:
            await profiles.async_update(legacy_profiles)
    if entry.entry_id not in profiles.room_settings:
        legacy_room_settings = {
            key: entry_values[key]
            for key in (
                CONF_CONTROL_ENABLED,
                CONF_IDLE_TEMPERATURE,
                CONF_HYSTERESIS,
                CONF_OVERSHOOT_LIMIT,
                CONF_PREHEAT_MAX_HOURS,
                CONF_OVERRIDE_TTL,
                CONF_LEARNING_ENABLED,
                "office_pilot",
            )
            if key in entry_values
        }
        if legacy_room_settings:
            await profiles.async_update_room(entry.entry_id, legacy_room_settings)
    coordinator = RoomCoordinator(hass, entry, profiles)
    coordinator.update_state_listeners()
    await coordinator.async_config_entry_first_refresh()
    domain_data[entry.entry_id] = coordinator
    await _async_register_panel(hass)
    await _async_register_services(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: config_entries.ConfigEntry) -> bool:
    """Unload a room without affecting any existing heating configuration."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    coordinator = hass.data[DOMAIN].get(entry.entry_id)
    if coordinator is not None:
        coordinator.remove_state_listeners()
    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not any(hasattr(value, "async_request_refresh") for value in hass.data[DOMAIN].values()):
        frontend.async_remove_panel(hass, "smart-heating", warn_if_unknown=False)
        hass.data[DOMAIN]["panel_registered"] = False
    return True

