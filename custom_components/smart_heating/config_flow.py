"""Short config flow: device selection lives here, daily use lives in the panel."""

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CLIMATE_ENTITY,
    CONF_OFFICE_PILOT,
    CONF_ROOM_NAME,
    CONF_ROOM_SENSOR,
    DOMAIN,
)


def _room_schema(values: dict, include_pilot: bool = True) -> vol.Schema:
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
    }
    if include_pilot:
        schema[vol.Optional(CONF_OFFICE_PILOT, default=values.get(CONF_OFFICE_PILOT, True))] = bool
    return vol.Schema(schema)


class SmartHeatingConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up one independently configured room."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_CLIMATE_ENTITY])
            self._abort_if_unique_id_configured()
            user_input[CONF_ROOM_NAME] = user_input[CONF_ROOM_NAME].strip()
            if user_input[CONF_ROOM_SENSOR] == user_input[CONF_CLIMATE_ENTITY]:
                errors["base"] = "sensor_must_be_temperature_sensor"
            else:
                return self.async_create_entry(title=user_input[CONF_ROOM_NAME], data=user_input)
        return self.async_show_form(step_id="user", data_schema=_room_schema(user_input or {}), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SmartHeatingOptionsFlow()


class SmartHeatingOptionsFlow(config_entries.OptionsFlowWithReload):
    """Keep options limited to entity mapping and the pilot label."""

    async def async_step_init(self, user_input=None):
        values = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            user_input[CONF_ROOM_NAME] = user_input[CONF_ROOM_NAME].strip()
            self.hass.config_entries.async_update_entry(self.config_entry, title=user_input[CONF_ROOM_NAME])
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=_room_schema(values, include_pilot=False))

