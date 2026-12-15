"""Weekly valve exercising for explicitly enabled room thermostats."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.helpers.event import async_track_time_change

from .const import (
    CONF_MASTER_OFF_ENTITY,
    CONF_OUTDOOR_CUTOFF,
    CONF_OUTDOOR_SENSOR,
    CONF_VALVE_PROTECTION_ENABLED,
    DOMAIN,
)
from .safety import valve_protection_allowed

_LOGGER = logging.getLogger(__name__)


class ValveProtectionManager:
    """Runs one serialized weekly sequence for rooms that enabled the feature."""

    def __init__(self, hass) -> None:
        self.hass = hass
        self._running = False
        self._cancel = async_track_time_change(
            hass, self._async_weekly_run, hour=12, minute=0, second=0
        )

    def cancel(self) -> None:
        """Stop future scheduled runs when the last room is unloaded."""
        self._cancel()

    async def _async_weekly_run(self, now) -> None:
        if now.weekday() != 0:
            return
        if self._running:
            return
        self._running = True
        try:
            domain_data = self.hass.data.get(DOMAIN, {})
            profiles = domain_data.get("profiles")
            if profiles is None:
                return
            values = profiles.values
            master_entity = values.get(CONF_MASTER_OFF_ENTITY)
            master = self.hass.states.get(master_entity) if master_entity else None
            outdoor_entity = values.get(CONF_OUTDOOR_SENSOR)
            outdoor = self.hass.states.get(outdoor_entity) if outdoor_entity else None
            if not valve_protection_allowed(
                bool(master_entity),
                master.state if master else None,
                outdoor.state if outdoor else None,
                outdoor.attributes.get("unit_of_measurement") if outdoor else None,
                float(values.get(CONF_OUTDOOR_CUTOFF, 18.0)),
            ):
                return

            rooms = [
                coordinator
                for coordinator in tuple(domain_data.values())
                if hasattr(coordinator, "async_request_refresh")
                and coordinator.options.get(CONF_VALVE_PROTECTION_ENABLED, False)
            ]
            for coordinator in rooms:
                try:
                    await self._async_exercise_room(coordinator)
                except Exception:
                    _LOGGER.exception("Valve protection failed for room %s", coordinator.entry.title)
        finally:
            self._running = False

    async def _async_exercise_room(self, coordinator) -> None:
        entity_id = coordinator.climate_entity
        climate = self.hass.states.get(entity_id)
        if climate is None or climate.state in ("unknown", "unavailable"):
            _LOGGER.warning("Valve protection skipped for %s: climate unavailable", entity_id)
            return
        modes = climate.attributes.get("hvac_modes", [])
        if "heat" not in modes:
            _LOGGER.warning("Valve protection skipped for %s: heat mode unsupported", entity_id)
            return
        try:
            restore_temperature = float(climate.attributes["temperature"])
        except (KeyError, TypeError, ValueError):
            _LOGGER.warning("Valve protection skipped for %s: target temperature unavailable", entity_id)
            return
        restore_mode = climate.state if climate.state in modes else "off"

        async def set_mode(mode: str) -> None:
            await self.hass.services.async_call(
                "climate", "set_hvac_mode",
                {"entity_id": entity_id, "hvac_mode": mode}, blocking=True,
            )

        async def set_temperature(value: float) -> None:
            await self.hass.services.async_call(
                "climate", "set_temperature",
                {"entity_id": entity_id, "temperature": value}, blocking=True,
            )

        coordinator.valve_protection_active = True
        try:
            await coordinator.async_request_refresh()
            await set_mode("heat")
            await set_temperature(23)
            await asyncio.sleep(120)
            await set_temperature(12)
            await asyncio.sleep(60)
        except Exception:
            _LOGGER.exception("Valve protection sequence failed for %s", entity_id)
        finally:
            try:
                await set_temperature(restore_temperature)
            except Exception:
                _LOGGER.exception("Could not restore the target temperature after valve protection for %s", entity_id)
            try:
                await set_mode(restore_mode)
            except Exception:
                _LOGGER.exception("Could not restore the HVAC mode after valve protection for %s", entity_id)
            coordinator.valve_protection_active = False
            await coordinator.async_request_refresh()
