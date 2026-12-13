"""Tests for guarded external-temperature synchronization."""

import sys
import types
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).parents[1] / "custom_components" / "smart_heating"
package = types.ModuleType("smart_heating")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("smart_heating", package)
spec = spec_from_file_location("smart_heating.temperature_sync", ROOT / "temperature_sync.py")
temperature_sync = module_from_spec(spec)
sys.modules["smart_heating.temperature_sync"] = temperature_sync
spec.loader.exec_module(temperature_sync)


def state(entity_id, value, attributes):
    return SimpleNamespace(entity_id=entity_id, state=value, attributes=attributes)


class TemperatureSyncTests(unittest.TestCase):
    def setUp(self):
        self.sensor = state("sensor.room", "20.44", {"unit_of_measurement": "°C", "device_class": "temperature"})
        self.target = state("number.trv_external_temperature_input", "21.0", {
            "unit_of_measurement": "°C", "device_class": "temperature", "min": 0, "max": 99.9, "step": 0.1,
        })

    def test_rounds_source_to_target_step(self):
        self.assertEqual(
            temperature_sync.prepare_temperature_sync(self.sensor, self.target),
            ("ready", 20.4),
        )

    def test_ignores_small_differences(self):
        self.target.state = "20.4"
        self.assertEqual(
            temperature_sync.prepare_temperature_sync(self.sensor, self.target),
            ("already_current", 20.4),
        )

    def test_rejects_bad_sensor_and_unit_mismatch(self):
        self.sensor.state = "unavailable"
        self.assertEqual(temperature_sync.prepare_temperature_sync(self.sensor, self.target), ("sensor_unavailable", None))
        self.sensor.state = "20.4"
        self.sensor.attributes["unit_of_measurement"] = "°F"
        self.assertEqual(temperature_sync.prepare_temperature_sync(self.sensor, self.target), ("sensor_unit_invalid", None))

    def test_rejects_out_of_range_value_and_non_temperature_number(self):
        self.sensor.state = "101"
        self.assertEqual(temperature_sync.prepare_temperature_sync(self.sensor, self.target), ("value_invalid", None))
        self.sensor.state = "20"
        self.target.attributes["device_class"] = "temperature_delta"
        self.assertEqual(temperature_sync.prepare_temperature_sync(self.sensor, self.target), ("target_not_temperature", None))

    def test_accepts_celsius_input_number_helper(self):
        target = state("input_number.external_temperature", "20", {
            "unit_of_measurement": "°C", "min": 5, "max": 30, "step": 0.5,
        })
        self.assertEqual(temperature_sync.prepare_temperature_sync(self.sensor, target), ("ready", 20.5))

    def test_external_source_picker_excludes_unrelated_external_sensor_selects(self):
        self.assertTrue(temperature_sync.supports_external_temperature_source(
            "select.room_temperature_sensor", ["local_temperature", "remote_temperature"], "Temperature sensor"
        ))
        self.assertTrue(temperature_sync.supports_external_temperature_source(
            "select.room_temperature_source", ["internal", "external"], "Temperature source"
        ))
        self.assertFalse(temperature_sync.supports_external_temperature_source(
            "select.aqara_w100_sensor", ["internal", "external"], "Aqara W100 Sensor"
        ))


if __name__ == "__main__":
    unittest.main()
