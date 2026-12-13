"""Override source priorities and expiry tests without Home Assistant."""

import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).parents[1] / "custom_components" / "smart_heating"
package = types.ModuleType("smart_heating")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("smart_heating", package)
for name in ("const", "override"):
    full_name = f"smart_heating.{name}"
    spec = spec_from_file_location(full_name, ROOT / f"{name}.py")
    module = module_from_spec(spec)
    sys.modules[full_name] = module
    spec.loader.exec_module(module)

make_override = sys.modules["smart_heating.override"].make_override
active_override = sys.modules["smart_heating.override"].active_override


class OverrideTests(unittest.TestCase):
    def test_external_thermostat_change_sits_below_manual_and_safety(self):
        now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        thermostat = make_override(21.0, "thermostat", now, timedelta(hours=2))
        manual = make_override(22.0, "manual", now, timedelta(hours=2))
        safety = make_override(16.0, "safety", now, timedelta(hours=2))
        self.assertLess(thermostat.priority, manual.priority)
        self.assertLess(manual.priority, safety.priority)

    def test_override_expires_at_its_deadline(self):
        now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        override = make_override(21.0, "thermostat", now, timedelta(minutes=10))
        self.assertIsNotNone(active_override(override, now + timedelta(minutes=9)))
        self.assertIsNone(active_override(override, now + timedelta(minutes=10)))


if __name__ == "__main__":
    unittest.main()
