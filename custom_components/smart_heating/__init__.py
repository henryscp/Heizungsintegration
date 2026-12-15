"""Smart Heating Control integration."""

import json
import re
from pathlib import Path

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    CONF_AWAY_TEMPERATURE,
    CONF_COMFORT_TEMPERATURE,
    CONF_CONTROL_ENABLED,
    CONF_ECO_TEMPERATURE,
    CONF_HYSTERESIS,
    CONF_IDLE_TEMPERATURE,
    CONF_HOUSEHOLD_PRESENCE,
    CONF_MASTER_OFF_ENTITY, CONF_OUTDOOR_SENSOR, CONF_OUTDOOR_CUTOFF,
    CONF_EXTERNAL_TEMP_INPUT, CONF_EXTERNAL_TEMP_SYNC,
    CONF_EXTERNAL_TEMP_SOURCE_SELECT,
    CONF_EXTERNAL_HEATING_REQUEST, CONF_EXTERNAL_HEATING_TARGET,
    CONF_W100_SETPOINT_ENTITY,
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
from .w100 import changed_setpoint
from .temperature_sync import supports_external_temperature_source
from .valve_protection import ValveProtectionManager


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
        module_url="/smart-heating/panel.js?v=0.6.0",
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
        "w100_max_duration_minutes": (5, 1440),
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
        elif key == "w100_reset_time":
            if not isinstance(raw, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", raw):
                raise HomeAssistantError("w100_reset_time must use HH:MM format")
            result[key] = raw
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

    async def set_w100_binding(call: ServiceCall) -> None:
        entity_id = call.data.get("entity_id") or None
        if entity_id and not (entity_id.startswith("climate.") or entity_id.startswith("input_number.")):
            raise HomeAssistantError("Der W100-Eingang muss ein Climate- oder Zahlenhelfer sein")
        if entity_id and hass.states.get(entity_id) is None:
            raise HomeAssistantError("Die ausgewählte Sollwertquelle wurde nicht gefunden")
        room_ids = call.data.get("room_ids", [])
        known_rooms = {key for key, value in hass.data[DOMAIN].items() if hasattr(value, "async_request_refresh")}
        if any(room_id not in known_rooms for room_id in room_ids):
            raise HomeAssistantError("Die Auswahl enthält einen unbekannten Heizungsraum")
        await manager().async_set_w100_binding(entity_id, room_ids)
        _async_update_w100_listener(hass, manager())
        await refresh_rooms()

    async def clear_temporary_normal(call: ServiceCall) -> None:
        await manager().async_clear_temporary_normal(call.data.get("room_id"))
        await refresh_rooms()

    async def set_profile(call: ServiceCall) -> None:
        profile = call.data["profile"]
        if profile not in PROFILE_MODES:
            raise HomeAssistantError("Unknown heating profile")
        await manager().async_set_profile(profile)
        await refresh_rooms()

    async def set_global_settings(call: ServiceCall) -> None:
        values = _validate_numbers(call.data)
        for key, domains in ((CONF_MASTER_OFF_ENTITY, ("input_boolean.", "switch.", "binary_sensor.")), (CONF_OUTDOOR_SENSOR, ("sensor.",))):
            if key in call.data:
                entity_id = call.data[key] or None
                if entity_id and not entity_id.startswith(domains):
                    raise HomeAssistantError(f"{key} has an incompatible entity domain")
                if entity_id and hass.states.get(entity_id) is None:
                    raise HomeAssistantError(f"{key} entity was not found")
                values[key] = entity_id
        if CONF_OUTDOOR_CUTOFF in call.data:
            try:
                cutoff = float(call.data[CONF_OUTDOOR_CUTOFF])
            except (TypeError, ValueError) as err:
                raise HomeAssistantError("outdoor_heating_cutoff must be numeric") from err
            if not 5 <= cutoff <= 35:
                raise HomeAssistantError("outdoor_heating_cutoff must be between 5 and 35 °C")
            values[CONF_OUTDOOR_CUTOFF] = cutoff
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
        for key in ("control_enabled", "office_pilot", "valve_protection_enabled"):
            if key in raw:
                if not isinstance(raw[key], bool):
                    raise HomeAssistantError(f"{key} must be true or false")
                room_values[key] = raw[key]
        for key in (CONF_WINDOW_SENSORS, CONF_ROOM_PRESENCE_SENSORS):
            if key in raw:
                room_values[key] = _validate_entity_ids(raw[key], "binary_sensor", key)
        if CONF_EXTERNAL_TEMP_INPUT in raw:
            entity_id = raw[CONF_EXTERNAL_TEMP_INPUT] or None
            if entity_id:
                if not entity_id.startswith(("number.", "input_number.")):
                    raise HomeAssistantError("Der externe Temperatureingang muss eine Number-Entität sein")
                state = hass.states.get(entity_id)
                if state is None:
                    raise HomeAssistantError("Der ausgewählte Temperatureingang wurde nicht gefunden")
                unit = state.attributes.get("unit_of_measurement")
                device_class = state.attributes.get("device_class")
                is_input_number = entity_id.startswith("input_number.")
                compatible_class = device_class == "temperature" or (is_input_number and device_class is None)
                if unit not in ("°C", "C", "℃") or not compatible_class:
                    raise HomeAssistantError("Der Temperatureingang muss eine kompatible °C-Temperatur-Entität sein")
            room_values[CONF_EXTERNAL_TEMP_INPUT] = entity_id
        if CONF_EXTERNAL_TEMP_SYNC in raw:
            enabled = raw[CONF_EXTERNAL_TEMP_SYNC]
            if not isinstance(enabled, bool):
                raise HomeAssistantError("external_temperature_sync_enabled muss true oder false sein")
            configured_target = room_values.get(
                CONF_EXTERNAL_TEMP_INPUT,
                manager().room_settings.get(room_id, {}).get(CONF_EXTERNAL_TEMP_INPUT),
            )
            if enabled and not configured_target:
                raise HomeAssistantError("Wähle zuerst den externen Temperatureingang des Thermostats aus")
            room_values[CONF_EXTERNAL_TEMP_SYNC] = enabled
        if CONF_EXTERNAL_TEMP_SOURCE_SELECT in raw:
            entity_id = raw[CONF_EXTERNAL_TEMP_SOURCE_SELECT] or None
            if entity_id:
                if not entity_id.startswith("select."):
                    raise HomeAssistantError("Die externe Temperaturquelle muss eine Select-Entität sein")
                state = hass.states.get(entity_id)
                if state is None:
                    raise HomeAssistantError("Die ausgewählte Temperaturquellen-Auswahl wurde nicht gefunden")
                options = state.attributes.get("options", [])
                if not supports_external_temperature_source(
                    entity_id, options, state.attributes.get("friendly_name", "")
                ):
                    raise HomeAssistantError("Die Auswahl bietet keine erkannte externe Temperaturquelle")
            room_values[CONF_EXTERNAL_TEMP_SOURCE_SELECT] = entity_id
        if CONF_UNOCCUPIED_PROFILE in raw:
            profile = raw[CONF_UNOCCUPIED_PROFILE]
            if profile not in ("normal", "night", "comfort", "eco", "away"):
                raise HomeAssistantError("Unknown profile for an unoccupied room")
            room_values[CONF_UNOCCUPIED_PROFILE] = profile
        previous_room_settings = manager().room_settings.get(room_id, {})
        disable_temperature_sync = (
            previous_room_settings.get(CONF_EXTERNAL_TEMP_SYNC, False)
            and raw.get(CONF_EXTERNAL_TEMP_SYNC) is False
        )
        if disable_temperature_sync:
            source_select = room_values.get(CONF_EXTERNAL_TEMP_SOURCE_SELECT) or previous_room_settings.get(CONF_EXTERNAL_TEMP_SOURCE_SELECT)
            source_state = hass.states.get(source_select) if source_select else None
            if source_state and "local_temperature" in source_state.attributes.get("options", []):
                try:
                    await hass.services.async_call(
                        "select",
                        "select_option",
                        {"entity_id": source_select, "option": "local_temperature"},
                        blocking=True,
                    )
                except Exception as err:
                    raise HomeAssistantError("Der Thermostat konnte nicht auf seinen eigenen Temperaturfühler zurückgestellt werden") from err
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
    hass.services.async_register(DOMAIN, "set_global_settings", set_global_settings, schema=vol.Schema({vol.Extra: vol.Any(float, int, str, bool, None)}))
    hass.services.async_register(DOMAIN, "set_household_presence", set_household_presence, schema=vol.Schema({vol.Required("entity_ids"): [str]}))
    hass.services.async_register(DOMAIN, "set_room_settings", set_room_settings, schema=vol.Schema({vol.Required("room_id"): str, vol.Required("settings_json"): str}))
    hass.services.async_register(DOMAIN, "set_room_schedule", set_room_schedule, schema=vol.Schema({vol.Required("room_id"): str, vol.Required("schedule_json"): str}))
    hass.services.async_register(DOMAIN, "set_override", set_override)
    hass.services.async_register(DOMAIN, "clear_override", clear_override)
    hass.services.async_register(DOMAIN, "set_w100_binding", set_w100_binding, schema=vol.Schema({
        vol.Optional("entity_id"): str,
        vol.Optional("room_ids", default=[]): [str],
    }))
    hass.services.async_register(DOMAIN, "clear_temporary_normal", clear_temporary_normal, schema=vol.Schema({vol.Optional("room_id"): str}))
    domain_data["services_registered"] = True


def _async_update_w100_listener(hass: HomeAssistant, profiles: GlobalProfiles) -> None:
    """Listen to legacy W100 inputs and room-specific configured setpoint sources."""
    domain_data = hass.data[DOMAIN]
    cancel = domain_data.pop("w100_listener_cancel", None)
    if cancel:
        cancel()
    bindings = {}
    for room_id, entity_id in profiles.values.get("w100_room_bindings", {}).items():
        if entity_id:
            bindings.setdefault(entity_id, []).append(room_id)
    for entry in hass.config_entries.async_entries(DOMAIN):
        entity_id = {**entry.data, **entry.options}.get(CONF_W100_SETPOINT_ENTITY)
        if entity_id:
            room_ids = bindings.setdefault(entity_id, [])
            if entry.entry_id not in room_ids:
                room_ids.append(entry.entry_id)
    legacy_entity_id = profiles.values.get("w100_entity")
    entity_ids = set(bindings)
    if legacy_entity_id:
        entity_ids.add(legacy_entity_id)
    if not entity_ids:
        return

    async def handle_w100_change(event) -> None:
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")
        entity_id = event.data.get("entity_id")
        temperature = changed_setpoint(entity_id, old_state, new_state)
        if temperature is None:
            return
        applied = await profiles.async_apply_w100_setpoint(entity_id, temperature)
        for room_id in bindings.get(entity_id, []):
            applied = await profiles.async_apply_room_w100_setpoint(room_id, entity_id, temperature) or applied
        if applied:
            for room_id in bindings.get(entity_id, []):
                room = hass.data[DOMAIN].get(room_id)
                if hasattr(room, "clear_override"):
                    room.clear_override()
            for room in tuple(hass.data[DOMAIN].values()):
                if hasattr(room, "async_request_refresh"):
                    await room.async_request_refresh()

    domain_data["w100_listener_cancel"] = async_track_state_change_event(hass, list(entity_ids), handle_w100_change)


async def async_setup_entry(hass: HomeAssistant, entry: config_entries.ConfigEntry) -> bool:
    """Set up one isolated room controller and the graphical panel."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    profiles = domain_data.get("profiles")
    if profiles is None:
        profiles = GlobalProfiles(hass)
        await profiles.async_load()
        domain_data["profiles"] = profiles
    entry_values = {**entry.data, **entry.options}
    await profiles.async_migrate_legacy_w100(
        [configured_entry.entry_id for configured_entry in hass.config_entries.async_entries(DOMAIN)]
    )
    if CONF_W100_SETPOINT_ENTITY in entry_values:
        await profiles.async_set_room_w100_binding(
            entry.entry_id, entry_values.get(CONF_W100_SETPOINT_ENTITY)
        )
    if entry_values.get("office_pilot") and CONF_HOUSEHOLD_PRESENCE in entry_values:
        await profiles.async_set_household_presence(
            _validate_entity_ids(
                entry_values[CONF_HOUSEHOLD_PRESENCE], "person", CONF_HOUSEHOLD_PRESENCE
            )
        )
    if entry_values.get("office_pilot"):
        global_safety_values = {
            key: entry_values[key]
            for key in (
                CONF_MASTER_OFF_ENTITY,
                CONF_OUTDOOR_SENSOR,
                CONF_OUTDOOR_CUTOFF,
            )
            if key in entry_values
        }
        if global_safety_values:
            await profiles.async_update(global_safety_values)
            for coordinator in tuple(domain_data.values()):
                if hasattr(coordinator, "update_state_listeners"):
                    coordinator.update_state_listeners()
    migrated_values = await profiles.async_migrate_device_mapping(entry.entry_id, entry_values)
    mapping_keys = (
        CONF_EXTERNAL_TEMP_INPUT, CONF_EXTERNAL_TEMP_SYNC,
        CONF_EXTERNAL_TEMP_SOURCE_SELECT, CONF_WINDOW_SENSORS,
        CONF_ROOM_PRESENCE_SENSORS, CONF_W100_SETPOINT_ENTITY,
        CONF_EXTERNAL_HEATING_REQUEST, CONF_EXTERNAL_HEATING_TARGET,
    )
    migrated_mapping = {key: migrated_values[key] for key in mapping_keys if key in migrated_values}
    if any(entry_values.get(key) != value for key, value in migrated_mapping.items()):
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, **migrated_mapping}
        )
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
    if domain_data.get("valve_protection_manager") is None:
        domain_data["valve_protection_manager"] = ValveProtectionManager(hass)
    await _async_register_panel(hass)
    await _async_register_services(hass)
    _async_update_w100_listener(hass, profiles)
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
        valve_manager = hass.data[DOMAIN].pop("valve_protection_manager", None)
        if valve_manager is not None:
            valve_manager.cancel()
        cancel = hass.data[DOMAIN].pop("w100_listener_cancel", None)
        if cancel:
            cancel()
        frontend.async_remove_panel(hass, "smart-heating", warn_if_unknown=False)
        hass.data[DOMAIN]["panel_registered"] = False
    return True

