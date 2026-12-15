"""Tests for fail-safe heating and presence decisions."""

import sys
import types
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).parents[1] / "custom_components" / "smart_heating"
package = types.ModuleType("smart_heating")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("smart_heating", package)
spec = spec_from_file_location("smart_heating.safety", ROOT / "safety.py")
safety = module_from_spec(spec)
sys.modules["smart_heating.safety"] = safety
spec.loader.exec_module(safety)


class SafetyTests(unittest.TestCase):
    def test_open_or_unknown_window_blocks(self):
        self.assertTrue(safety.window_blocks_heating(["on"]))
        self.assertTrue(safety.window_blocks_heating(["unavailable"]))
        self.assertTrue(safety.window_blocks_heating([None]))

    def test_all_closed_windows_allow_normal_decisions(self):
        self.assertFalse(safety.window_blocks_heating(["off", "off"]))
        self.assertFalse(safety.window_blocks_heating([]))

    def test_household_is_away_only_when_every_person_is_not_home(self):
        self.assertTrue(safety.household_is_away(["not_home", "not_home"]))
        self.assertFalse(safety.household_is_away(["not_home", "home"]))
        self.assertFalse(safety.household_is_away(["not_home", "unavailable"]))
        self.assertFalse(safety.household_is_away([]))

    def test_unknown_room_presence_is_treated_as_occupied(self):
        self.assertTrue(safety.room_presence_clear(["off", "off"]))
        self.assertFalse(safety.room_presence_clear(["off", "on"]))
        self.assertFalse(safety.room_presence_clear(["unavailable"]))
        self.assertFalse(safety.room_presence_clear([]))

    def test_master_switch_on_enables_heating_and_off_blocks_it(self):
        self.assertFalse(safety.master_off_blocks("on"))
        self.assertTrue(safety.master_off_blocks("off"))
        self.assertTrue(safety.master_off_blocks("unavailable"))

    def test_outdoor_cutoff_and_unavailable_sensor(self):
        self.assertTrue(safety.outdoor_temperature_blocks("18", 18))
        self.assertFalse(safety.outdoor_temperature_blocks("17.9", 18))
        self.assertTrue(safety.outdoor_temperature_blocks("unknown", 18))
        self.assertTrue(safety.outdoor_temperature_blocks("20", 18, unit="°F"))
        self.assertTrue(safety.outdoor_temperature_blocks("20", 18, unit=None))

    def test_valve_protection_requires_master_off_or_warm_outdoors(self):
        self.assertTrue(safety.valve_protection_allowed(True, "off", "6", "°C", 16.5))
        self.assertFalse(safety.valve_protection_allowed(True, "on", "6", "°C", 16.5))
        self.assertTrue(safety.valve_protection_allowed(True, "on", "17", "°C", 16.5))
        self.assertFalse(safety.valve_protection_allowed(True, "unavailable", "unknown", "°C", 16.5))
        self.assertFalse(safety.valve_protection_allowed(False, None, "20", "°F", 16.5))
        self.assertFalse(safety.valve_protection_allowed(False, None, "1000", "°C", 16.5))


if __name__ == "__main__":
    unittest.main()
