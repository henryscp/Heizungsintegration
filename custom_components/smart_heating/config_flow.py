"""Short config flow: device selection lives here, daily use lives in the panel."""

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CLIMATE_ENTITY,
    CONF_EXTERNAL_TEMP_INPUT,
    CONF_EXTERNAL_TEMP_SOURCE_SELECT,
    CONF_EXTERNAL_TEMP_SYNC,
    CONF_HOUSEHOLD_PRESENCE,
    CONF_ROOM_PRESENCE_SENSORS,
    CONF_OFFICE_PILOT,
    CONF_ROOM_NAME,
    CONF_ROOM_SENSOR,
    CONF_WINDOW_SENSORS,
    DOMAIN,
)
from .temperature_sync import supports_external_temperature_source


def _validate_mapping(hass, values: dict) -> str | None:
    """Validate chosen thermostat options against the entities that exist."""
    target_id = values.get(CONF_EXTERNAL_TEMP_INPUT)
    if target_id:
        target = hass.states.get(target_id)
        if target is None:
            return "external_temperature_input_not_found"
        unit = target.attributes.get("unit_of_measurement")
        device_class = target.attributes.get("device_class")
        input_number = target_id.startswith("input_number.")
        if unit not in ("°C", "C", "℃") or not (
            device_class == "temperature" or (input_number and device_class is None)
        ):
            return "external_temperature_input_invalid"
    source_id = values.get(CONF_EXTERNAL_TEMP_SOURCE_SELECT)
    if source_id and not target_id:
        return "external_temperature_source_requires_input"
    if source_id:
        source = hass.states.get(source_id)
        if source is None or not supports_external_temperature_source(
            source_id,
            source.attributes.get("options", []) if source else [],
            source.attributes.get("friendly_name", "") if source else "",
        ):
            return "external_temperature_source_invalid"
    return None


def _room_schema(values: dict) -> vol.Schema:
    room_name = vol.Required(CONF_ROOM_NAME, default=values.get(CONF_ROOM_NAME, "Büro (Pilot)"))
    sensor_field = vol.Required(CONF_ROOM_SENSOR, default=values[CONF_ROOM_SENSOR]) if values.get(CONF_ROOM_SENSOR) else vol.Required(CONF_ROOM_SENSOR)
    climate_field = vol.Required(CONF_CLIMATE_ENTITY, default=values[CONF_CLIMATE_ENTITY]) if values.get(CONF_CLIMATE_ENTITY) else vol.Required(CONF_CLIMATE_ENTITY)
    schema = {
        room_name: str,
        sensor_field: selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
        ),
        climate_field: selector.EntitySelector(
            selector.EntitySelectorConfig(domain="climate")
        ),
        vol.Optional(
            CONF_EXTERNAL_TEMP_INPUT,
            default=values.get(CONF_EXTERNAL_TEMP_INPUT) or None,
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain=["number", "input_number"], multiple=False
            )
        ),
        vol.Optional(
            CONF_EXTERNAL_TEMP_SOURCE_SELECT,
            default=values.get(CONF_EXTERNAL_TEMP_SOURCE_SELECT) or None,
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="select", multiple=False)
        ),
        vol.Optional(
            CONF_WINDOW_SENSORS, default=values.get(CONF_WINDOW_SENSORS, [])
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
        ),
        vol.Optional(
            CONF_ROOM_PRESENCE_SENSORS,
            default=values.get(CONF_ROOM_PRESENCE_SENSORS, []),
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
        ),
    }
    if values.get(CONF_OFFICE_PILOT, False):
        schema[vol.Optional(
            CONF_HOUSEHOLD_PRESENCE,
            default=values.get(CONF_HOUSEHOLD_PRESENCE, []),
        )] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="person", multiple=True)
        )
    return vol.Schema(schema)


class SmartHeatingConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up one independently configured room."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        values = dict(user_input or {})
        if CONF_OFFICE_PILOT not in values:
            values[CONF_OFFICE_PILOT] = not self.hass.config_entries.async_entries(DOMAIN)
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_CLIMATE_ENTITY])
            self._abort_if_unique_id_configured()
            user_input[CONF_ROOM_NAME] = user_input[CONF_ROOM_NAME].strip()
            user_input[CONF_OFFICE_PILOT] = not self.hass.config_entries.async_entries(DOMAIN)
            user_input[CONF_EXTERNAL_TEMP_SYNC] = bool(user_input.get(CONF_EXTERNAL_TEMP_INPUT))
            for key in (CONF_EXTERNAL_TEMP_INPUT, CONF_EXTERNAL_TEMP_SOURCE_SELECT):
                user_input[key] = user_input.get(key) or None
            mapping_error = _validate_mapping(self.hass, user_input)
            if mapping_error:
                errors["base"] = mapping_error
            elif user_input[CONF_ROOM_SENSOR] == user_input[CONF_CLIMATE_ENTITY]:
                errors["base"] = "sensor_must_be_temperature_sensor"
            else:
                return self.async_create_entry(title=user_input[CONF_ROOM_NAME], data=user_input)
        return self.async_show_form(step_id="user", data_schema=_room_schema(values), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SmartHeatingOptionsFlow()


class SmartHeatingOptionsFlow(config_entries.OptionsFlowWithReload):
    """Keep device mapping, including external temperature sync, with room devices."""

    async def async_step_init(self, user_input=None):
        values = {**self.config_entry.data, **self.config_entry.options}
        profiles = self.hass.data.get(DOMAIN, {}).get("profiles")
        legacy_room_settings = profiles.room_settings.get(self.config_entry.entry_id, {}) if profiles else {}
        if "office_pilot" in legacy_room_settings:
            values[CONF_OFFICE_PILOT] = legacy_room_settings["office_pilot"]
        if CONF_OFFICE_PILOT in values and values[CONF_OFFICE_PILOT] and CONF_HOUSEHOLD_PRESENCE not in values and profiles:
            values[CONF_HOUSEHOLD_PRESENCE] = profiles.values.get(CONF_HOUSEHOLD_PRESENCE, [])
        if user_input is not None:
            user_input[CONF_ROOM_NAME] = user_input[CONF_ROOM_NAME].strip()
            user_input[CONF_EXTERNAL_TEMP_SYNC] = bool(user_input.get(CONF_EXTERNAL_TEMP_INPUT))
            for key in (CONF_EXTERNAL_TEMP_INPUT, CONF_EXTERNAL_TEMP_SOURCE_SELECT):
                user_input[key] = user_input.get(key) or None
            mapping_error = _validate_mapping(self.hass, user_input)
            if mapping_error:
                errors = {"base": mapping_error}
            else:
                previous = {**self.config_entry.data, **self.config_entry.options}
                old_source = previous.get(CONF_EXTERNAL_TEMP_SOURCE_SELECT)
                new_source = user_input.get(CONF_EXTERNAL_TEMP_SOURCE_SELECT)
                if old_source and old_source != new_source:
                    source_state = self.hass.states.get(old_source)
                    if not source_state or "local_temperature" not in source_state.attributes.get("options", []):
                        errors = {"base": "external_temperature_source_restore_failed"}
                        return self.async_show_form(step_id="init", data_schema=_room_schema(values), errors=errors)
                    try:
                        await self.hass.services.async_call(
                            "select", "select_option",
                            {"entity_id": old_source, "option": "local_temperature"},
                            blocking=True,
                        )
                    except Exception:
                        errors = {"base": "external_temperature_source_restore_failed"}
                        return self.async_show_form(step_id="init", data_schema=_room_schema(values), errors=errors)
                self.hass.config_entries.async_update_entry(self.config_entry, title=user_input[CONF_ROOM_NAME])
                return self.async_create_entry(title="", data=user_input)
        else:
            errors = {}
        return self.async_show_form(step_id="init", data_schema=_room_schema(values), errors=errors)

