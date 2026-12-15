"""Constants for Smart Heating Control."""

from datetime import timedelta

DOMAIN = "smart_heating"
PLATFORMS = ["climate", "sensor", "switch", "select"]
CONF_ROOM_NAME = "room_name"
CONF_ROOM_SENSOR = "room_sensor"
CONF_CLIMATE_ENTITY = "climate_entity"
CONF_CONTROL_ENABLED = "control_enabled"
CONF_PROFILE = "profile"
CONF_NORMAL_TEMPERATURE = "normal_temperature"
CONF_NIGHT_TEMPERATURE = "night_temperature"
CONF_IDLE_TEMPERATURE = "idle_temperature"
CONF_COMFORT_TEMPERATURE = "comfort_temperature"
CONF_ECO_TEMPERATURE = "eco_temperature"
CONF_AWAY_TEMPERATURE = "away_temperature"
CONF_HYSTERESIS = "hysteresis"
CONF_PREHEAT_MAX_HOURS = "preheat_max_hours"
CONF_OVERRIDE_TTL = "override_ttl_minutes"
CONF_OVERSHOOT_LIMIT = "overshoot_limit"
CONF_LEARNING_ENABLED = "learning_enabled"
CONF_OFFICE_PILOT = "office_pilot"
CONF_WINDOW_SENSORS = "window_sensors"
CONF_ROOM_PRESENCE_SENSORS = "room_presence_sensors"
CONF_PRESENCE_TIMEOUT = "presence_timeout_minutes"
CONF_UNOCCUPIED_PROFILE = "unoccupied_profile"
CONF_HOUSEHOLD_PRESENCE = "household_presence_entities"
CONF_MASTER_OFF_ENTITY = "master_off_entity"
CONF_OUTDOOR_SENSOR = "outdoor_temperature_sensor"
CONF_OUTDOOR_CUTOFF = "outdoor_heating_cutoff"
CONF_EXTERNAL_TEMP_INPUT = "external_temperature_input_entity"
CONF_EXTERNAL_TEMP_SYNC = "external_temperature_sync_enabled"
CONF_EXTERNAL_TEMP_SOURCE_SELECT = "external_temperature_source_select_entity"
CONF_W100_SETPOINT_ENTITY = "w100_setpoint_entity"
CONF_EXTERNAL_HEATING_REQUEST = "external_heating_request_entity"
CONF_EXTERNAL_HEATING_TARGET = "external_heating_target_entity"
CONF_VALVE_PROTECTION_ENABLED = "valve_protection_enabled"
DEFAULTS = {
    CONF_CONTROL_ENABLED: False,
    CONF_OFFICE_PILOT: False,
    CONF_IDLE_TEMPERATURE: 16.0,
    CONF_NORMAL_TEMPERATURE: 20.0,
    CONF_NIGHT_TEMPERATURE: 20.5,
    CONF_COMFORT_TEMPERATURE: 20.0,
    CONF_ECO_TEMPERATURE: 18.0,
    CONF_AWAY_TEMPERATURE: 16.0,
    CONF_HYSTERESIS: 0.3,
    CONF_PREHEAT_MAX_HOURS: 2,
    CONF_OVERRIDE_TTL: 120,
    CONF_PRESENCE_TIMEOUT: 10,
    CONF_UNOCCUPIED_PROFILE: "eco",
    CONF_WINDOW_SENSORS: [],
    CONF_ROOM_PRESENCE_SENSORS: [],
    CONF_HOUSEHOLD_PRESENCE: [],
    CONF_MASTER_OFF_ENTITY: None,
    CONF_OUTDOOR_SENSOR: None,
    CONF_OUTDOOR_CUTOFF: 18.0,
    "w100_max_duration_minutes": 120,
    "w100_reset_time": "03:30",
    CONF_EXTERNAL_TEMP_INPUT: None,
    CONF_EXTERNAL_TEMP_SYNC: False,
    CONF_OVERSHOOT_LIMIT: 1.0,
    CONF_LEARNING_ENABLED: True,
    CONF_VALVE_PROTECTION_ENABLED: False,
}
UPDATE_INTERVAL = timedelta(seconds=30)
PROFILE_NORMAL = "normal"
PROFILE_NIGHT = "night"
PROFILE_COMFORT = "comfort"
PROFILE_ECO = "eco"
PROFILE_AWAY = "away"
PROFILE_SCHEDULE = "schedule"
PROFILES = (PROFILE_NORMAL, PROFILE_NIGHT, PROFILE_COMFORT, PROFILE_ECO, PROFILE_AWAY)
PROFILE_MODES = (PROFILE_SCHEDULE, *PROFILES)
OVERRIDE_PRIORITIES = {"schedule": 10, "profile": 20, "presence": 30, "thermostat": 40, "manual": 50, "safety": 100}
