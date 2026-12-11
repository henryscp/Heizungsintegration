"""One persistent, shared profile selection and target set for all rooms."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    CONF_AWAY_TEMPERATURE,
    CONF_COMFORT_TEMPERATURE,
    CONF_ECO_TEMPERATURE,
    CONF_NIGHT_TEMPERATURE,
    CONF_NORMAL_TARGET_ENTITY,
    CONF_NORMAL_TEMPERATURE,
    CONF_PROFILE,
    DEFAULTS,
    DOMAIN,
    PROFILES,
)


class GlobalProfiles:
    """Holds the shared profile values and normal-temperature source."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store = Store(hass, 1, f"{DOMAIN}_global_profiles")
        self.values = dict(DEFAULTS)
        self.values[CONF_PROFILE] = "comfort"
        self.values[CONF_NORMAL_TARGET_ENTITY] = None

    async def async_load(self) -> None:
        stored = await self.store.async_load()
        if stored:
            self.values.update(stored)

    async def async_update(self, values: dict) -> None:
        for key in (
            CONF_NORMAL_TEMPERATURE,
            CONF_NIGHT_TEMPERATURE,
            CONF_COMFORT_TEMPERATURE,
            CONF_ECO_TEMPERATURE,
            CONF_AWAY_TEMPERATURE,
            CONF_NORMAL_TARGET_ENTITY,
        ):
            if key in values:
                self.values[key] = values[key]
        await self.store.async_save(self.values)

    async def async_set_profile(self, profile: str) -> None:
        if profile in PROFILES:
            self.values[CONF_PROFILE] = profile
            await self.store.async_save(self.values)

    @property
    def profile(self) -> str:
        return self.values[CONF_PROFILE]

    def target(self) -> float:
        key = {
            "normal": CONF_NORMAL_TEMPERATURE,
            "night": CONF_NIGHT_TEMPERATURE,
            "comfort": CONF_COMFORT_TEMPERATURE,
            "eco": CONF_ECO_TEMPERATURE,
            "away": CONF_AWAY_TEMPERATURE,
        }[self.profile]
        if self.profile == "normal" and (entity_id := self.values.get(CONF_NORMAL_TARGET_ENTITY)):
            state = self.hass.states.get(entity_id)
            if state and state.state not in ("unknown", "unavailable"):
                try:
                    value = float(state.state)
                    if 5 <= value <= 30:
                        return value
                except (TypeError, ValueError):
                    pass
        return float(self.values[key])

