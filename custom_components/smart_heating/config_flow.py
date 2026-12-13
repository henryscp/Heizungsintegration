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
    CONF_MASTER_OFF_ENTITY,
    CONF_MASTER_ON_MEANS_HEATING,
    CONF_OUTDOOR_SENSOR,
    CONF_OUTDOOR_CUTOFF,
    CONF_ROOM_PRESENCE_SENSORS,
    CONF_OFFICE_PILOT,
    CONF_ROOM_NAME,
    CONF_ROOM_SENSOR,
    CONF_WINDOW_SENSORS,
    CONF_W100_SETPOINT_ENTITY,
    DOMAIN,
)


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
    w100_id = values.get(CONF_W100_SETPOINT_ENTITY)
    if w100_id and hass.states.get(w100_id) is None:
        return "w100_entity_not_found"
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
        (vol.Optional(CONF_EXTERNAL_TEMP_INPUT, default=values[CONF_EXTERNAL_TEMP_INPUT])
         if values.get(CONF_EXTERNAL_TEMP_INPUT)
         else vol.Optional(CONF_EXTERNAL_TEMP_INPUT)): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain=["number", "input_number"], multiple=False
            )
        ),
        vol.Optional(
            CONF_WINDOW_SENSORS, default=values.get(CONF_WINDOW_SENSORS, [])
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
        ),
        (vol.Optional(CONF_W100_SETPOINT_ENTITY, default=values[CONF_W100_SETPOINT_ENTITY])
         if values.get(CONF_W100_SETPOINT_ENTITY)
         else vol.Optional(CONF_W100_SETPOINT_ENTITY)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["climate", "input_number"], multiple=False)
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
        for key, domains in (
            (CONF_MASTER_OFF_ENTITY, ["input_boolean", "switch", "binary_sensor"]),
            (CONF_OUTDOOR_SENSOR, ["sensor"]),
        ):
            field = vol.Optional(key, default=values[key]) if values.get(key) else vol.Optional(key)
            schema[field] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain=domains, multiple=False)
            )
        schema[vol.Optional(
            CONF_MASTER_ON_MEANS_HEATING,
            default=bool(values.get(CONF_MASTER_ON_MEANS_HEATING, False)),
        )] = selector.BooleanSelector()
        schema[vol.Optional(
            CONF_OUTDOOR_CUTOFF,
            default=values.get(CONF_OUTDOOR_CUTOFF, 18.0),
        )] = selector.NumberSelector(
            selector.NumberSelectorConfig(min=5, max=35, step=0.5, mode=selector.NumberSelectorMode.BOX)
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
            for key in (CONF_EXTERNAL_TEMP_INPUT, CONF_W100_SETPOINT_ENTITY):
                user_input[key] = user_input.get(key) or None
            user_input[CONF_EXTERNAL_TEMP_SOURCE_SELECT] = None
            if user_input[CONF_OFFICE_PILOT]:
                for key in (CONF_MASTER_OFF_ENTITY, CONF_OUTDOOR_SENSOR):
                    user_input[key] = user_input.get(key) or None
                user_input.setdefault(CONF_MASTER_ON_MEANS_HEATING, False)
                user_input.setdefault(CONF_OUTDOOR_CUTOFF, 18.0)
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
        is_pilot = bool(values.get(CONF_OFFICE_PILOT))
        if is_pilot and profiles:
            values[CONF_HOUSEHOLD_PRESENCE] = profiles.values.get(CONF_HOUSEHOLD_PRESENCE, values.get(CONF_HOUSEHOLD_PRESENCE, []))
            for key, default in (
                (CONF_MASTER_OFF_ENTITY, None),
                (CONF_MASTER_ON_MEANS_HEATING, False),
                (CONF_OUTDOOR_SENSOR, None),
                (CONF_OUTDOOR_CUTOFF, 18.0),
            ):
                values[key] = profiles.values.get(key, default)
        if user_input is not None:
            user_input[CONF_ROOM_NAME] = user_input[CONF_ROOM_NAME].strip()
            user_input[CONF_EXTERNAL_TEMP_SYNC] = bool(user_input.get(CONF_EXTERNAL_TEMP_INPUT))
            for key in (CONF_EXTERNAL_TEMP_INPUT, CONF_W100_SETPOINT_ENTITY):
                user_input[key] = user_input.get(key) or None
            user_input[CONF_EXTERNAL_TEMP_SOURCE_SELECT] = None
            is_pilot = bool(values.get(CONF_OFFICE_PILOT))
            if is_pilot:
                for key in (CONF_MASTER_OFF_ENTITY, CONF_OUTDOOR_SENSOR):
                    user_input[key] = user_input.get(key) or None
                user_input[CONF_MASTER_ON_MEANS_HEATING] = bool(
                    user_input.get(CONF_MASTER_ON_MEANS_HEATING, False)
                )
                try:
                    user_input[CONF_OUTDOOR_CUTOFF] = float(
                        user_input.get(CONF_OUTDOOR_CUTOFF, 18.0)
                    )
                except (TypeError, ValueError):
                    user_input[CONF_OUTDOOR_CUTOFF] = 18.0
                user_input[CONF_OFFICE_PILOT] = True
            mapping_error = _validate_mapping(self.hass, user_input)
            if mapping_error:
                errors = {"base": mapping_error}
            else:
                if is_pilot:
                    profiles = self.hass.data.get(DOMAIN, {}).get("profiles")
                    if profiles:
                        await profiles.async_update({
                            key: user_input[key]
                            for key in (
                                CONF_MASTER_OFF_ENTITY,
                                CONF_MASTER_ON_MEANS_HEATING,
                                CONF_OUTDOOR_SENSOR,
                                CONF_OUTDOOR_CUTOFF,
                            )
                        })
                self.hass.config_entries.async_update_entry(self.config_entry, title=user_input[CONF_ROOM_NAME])
                return self.async_create_entry(title="", data=user_input)
        else:
            errors = {}
        return self.async_show_form(step_id="init", data_schema=_room_schema(values), errors=errors)

