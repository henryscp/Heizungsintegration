"""Weekly schedule validation and selection tests without Home Assistant."""

import sys
import types
import unittest
from datetime import datetime
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).parents[1] / "custom_components" / "smart_heating"
package = types.ModuleType("smart_heating")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("smart_heating", package)
for name in ("const", "schedule"):
    full_name = f"smart_heating.{name}"
    spec = spec_from_file_location(full_name, ROOT / f"{name}.py")
    module = module_from_spec(spec)
    sys.modules[full_name] = module
    spec.loader.exec_module(module)

schedule = sys.modules["smart_heating.schedule"]


class ScheduleTests(unittest.TestCase):
    def test_default_schedule_has_midnight_stage_every_day(self):
        value = schedule.default_schedule()
        self.assertEqual(7, len(value))
        self.assertTrue(all(day[0] == {"start": "00:00", "profile": "comfort"} for day in value.values()))

    def test_profile_changes_at_selected_stage(self):
        value = schedule.default_schedule()
        value["0"] = [
            {"start": "00:00", "profile": "night"},
            {"start": "06:00", "profile": "normal"},
            {"start": "20:00", "profile": "comfort"},
        ]
        normalized = schedule.validate_schedule(value)
        self.assertEqual("normal", schedule.profile_at(normalized, datetime(2026, 12, 14, 8, 0)))
        self.assertEqual("comfort", schedule.profile_at(normalized, datetime(2026, 12, 14, 21, 0)))

    def test_next_transition_returns_next_local_stage(self):
        value = schedule.default_schedule()
        value["0"] = [{"start": "00:00", "profile": "night"}, {"start": "06:00", "profile": "normal"}]
        transition = schedule.next_transition(value, datetime(2026, 12, 14, 5, 0))
        self.assertEqual(datetime(2026, 12, 14, 6, 0), transition[0])
        self.assertEqual("normal", transition[1])

    def test_invalid_missing_midnight_stage_is_rejected(self):
        value = schedule.default_schedule()
        value["2"] = [{"start": "06:00", "profile": "normal"}]
        with self.assertRaises(ValueError):
            schedule.validate_schedule(value)

    def test_duplicate_times_are_rejected(self):
        value = schedule.default_schedule()
        value["4"] = [{"start": "00:00", "profile": "night"}, {"start": "00:00", "profile": "normal"}]
        with self.assertRaises(ValueError):
            schedule.validate_schedule(value)


if __name__ == "__main__":
    unittest.main()

