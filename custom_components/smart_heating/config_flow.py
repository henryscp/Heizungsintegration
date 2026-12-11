"""Config flow with selectors for all instance-specific entities."""

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CLIMATE_ENTITY, CONF_COMFORT_TEMPERATURE, CONF_CONTROL_ENABLED,
    CONF_ECO_TEMPERATURE, CONF_HYSTERESIS, CONF_IDLE_TEMPERATURE,
    CONF_LEARNING_ENABLED, CONF_OFFICE_PILOT, CONF_OVERRIDE_TTL,
    CONF_OVERSHOOT_LIMIT, CONF_ROOM_NAME, CONF_ROOM_SENSOR, CONF_SCHEDULE,
    CONF_PREHEAT_MAX_HOURS, CONF_AWAY_TEMPERATURE, CONF_NORMAL_TARGET_ENTITY,
    CONF_NORMAL_TEMPERATURE, CONF_NIGHT_TEMPERATURE, DEFAULTS, DOMAIN,
)


class SmartHeatingConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure one room without assuming its entity ids."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            climate = user_input[CONF_CLIMATE_ENTITY]
            await self.async_set_unique_id(climate)
            self._abort_if_unique_id_configured()
            room = user_input[CONF_ROOM_NAME].strip()
            user_input[CONF_ROOM_NAME] = room
            if user_input[CONF_ROOM_SENSOR] == climate:
                errors["base"] = "sensor_must_be_temperature_sensor"
            else:
                return self.async_create_entry(title=room, data=user_input)
        schema = vol.Schema({
            vol.Required(CONF_ROOM_NAME, default="Büro (Pilot)"): str,
            vol.Required(CONF_ROOM_SENSOR): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="temperature")),
            vol.Required(CONF_CLIMATE_ENTITY): selector.EntitySelector(selector.EntitySelectorConfig(domain="climate")),
            vol.Optional(CONF_SCHEDULE): selector.EntitySelector(selector.EntitySelectorConfig(domain="schedule")),
            vol.Optional(CONF_OFFICE_PILOT, default=True): bool,
            vol.Optional(CONF_CONTROL_ENABLED, default=False): bool,
            vol.Optional(CONF_IDLE_TEMPERATURE, default=16.0): selector.NumberSelector(selector.NumberSelectorConfig(min=5, max=25, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Optional(CONF_HYSTERESIS, default=DEFAULTS[CONF_HYSTERESIS]): selector.NumberSelector(selector.NumberSelectorConfig(min=0.1, max=2, step=0.1, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Optional(CONF_OVERSHOOT_LIMIT, default=DEFAULTS[CONF_OVERSHOOT_LIMIT]): selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=2, step=0.1, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Optional(CONF_PREHEAT_MAX_HOURS, default=DEFAULTS[CONF_PREHEAT_MAX_HOURS]): selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=4, step=0.25, unit_of_measurement="h", mode=selector.NumberSelectorMode.BOX)),
            vol.Optional(CONF_OVERRIDE_TTL, default=DEFAULTS[CONF_OVERRIDE_TTL]): selector.NumberSelector(selector.NumberSelectorConfig(min=5, max=1440, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX)),
            vol.Optional(CONF_LEARNING_ENABLED, default=True): bool,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SmartHeatingOptionsFlow()


class SmartHeatingOptionsFlow(config_entries.OptionsFlowWithReload):
    """Edit room targets, schedule and safe actuation settings."""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            manager = self.hass.data.get(DOMAIN, {}).get("profiles")
            if manager:
                await manager.async_update(user_input)
            return self.async_create_entry(title="", data=user_input)
        profiles = self.hass.data.get(DOMAIN, {}).get("profiles")
        values = {**DEFAULTS, **self.config_entry.data, **self.config_entry.options, **(profiles.values if profiles else {})}
        schema = vol.Schema({
            vol.Required(CONF_ROOM_NAME, default=values[CONF_ROOM_NAME]): str,
            vol.Required(CONF_ROOM_SENSOR, default=values[CONF_ROOM_SENSOR]): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="temperature")),
            vol.Required(CONF_CLIMATE_ENTITY, default=values[CONF_CLIMATE_ENTITY]): selector.EntitySelector(selector.EntitySelectorConfig(domain="climate")),
            vol.Optional(CONF_SCHEDULE, default=values.get(CONF_SCHEDULE)): selector.EntitySelector(selector.EntitySelectorConfig(domain="schedule")),
            vol.Optional(CONF_NORMAL_TARGET_ENTITY, default=(self.hass.data.get(DOMAIN, {}).get("profiles").values.get(CONF_NORMAL_TARGET_ENTITY) if self.hass.data.get(DOMAIN, {}).get("profiles") else None)): selector.EntitySelector(selector.EntitySelectorConfig(domain="input_number")),
            vol.Required(CONF_OFFICE_PILOT, default=values.get(CONF_OFFICE_PILOT, False)): bool,
            vol.Required(CONF_CONTROL_ENABLED, default=values.get(CONF_CONTROL_ENABLED, False)): bool,
            vol.Required(CONF_NORMAL_TEMPERATURE, default=values[CONF_NORMAL_TEMPERATURE]): selector.NumberSelector(selector.NumberSelectorConfig(min=5, max=30, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_NIGHT_TEMPERATURE, default=values[CONF_NIGHT_TEMPERATURE]): selector.NumberSelector(selector.NumberSelectorConfig(min=5, max=30, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_COMFORT_TEMPERATURE, default=values[CONF_COMFORT_TEMPERATURE]): selector.NumberSelector(selector.NumberSelectorConfig(min=5, max=30, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_ECO_TEMPERATURE, default=values[CONF_ECO_TEMPERATURE]): selector.NumberSelector(selector.NumberSelectorConfig(min=5, max=30, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_AWAY_TEMPERATURE, default=values[CONF_AWAY_TEMPERATURE]): selector.NumberSelector(selector.NumberSelectorConfig(min=5, max=30, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_IDLE_TEMPERATURE, default=values[CONF_IDLE_TEMPERATURE]): selector.NumberSelector(selector.NumberSelectorConfig(min=5, max=25, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_HYSTERESIS, default=values[CONF_HYSTERESIS]): selector.NumberSelector(selector.NumberSelectorConfig(min=0.1, max=2, step=0.1, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_OVERSHOOT_LIMIT, default=values[CONF_OVERSHOOT_LIMIT]): selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=2, step=0.1, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_PREHEAT_MAX_HOURS, default=values[CONF_PREHEAT_MAX_HOURS]): selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=4, step=0.25, unit_of_measurement="h", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_OVERRIDE_TTL, default=values[CONF_OVERRIDE_TTL]): selector.NumberSelector(selector.NumberSelectorConfig(min=5, max=1440, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_LEARNING_ENABLED, default=values[CONF_LEARNING_ENABLED]): bool,
        })
        return self.async_show_form(step_id="init", data_schema=schema)

