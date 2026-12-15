"""Tests for external automation driven room targets."""

import sys
import types
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).parents[1] / "custom_components" / "smart_heating"
package = types.ModuleType("smart_heating")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("smart_heating", package)
spec = spec_from_file_location("smart_heating.external_request", ROOT / "external_request.py")
external_request = module_from_spec(spec)
sys.modules["smart_heating.external_request"] = external_request
spec.loader.exec_module(external_request)


class ExternalRequestTests(unittest.TestCase):
    def test_active_signal_uses_celsius_target(self):
        self.assertEqual(external_request.active_external_target("on", "22.5", "°C"), 22.5)

    def test_inactive_or_unknown_signal_does_not_override_room_target(self):
        for state in ("off", "unknown", "unavailable", None):
            self.assertIsNone(external_request.active_external_target(state, "22", "°C"))

    def test_invalid_or_non_celsius_target_is_ignored(self):
        self.assertIsNone(external_request.active_external_target("on", "unknown", "°C"))
        self.assertIsNone(external_request.active_external_target("on", "22", "°F"))
        self.assertIsNone(external_request.active_external_target("on", "31", "°C"))
        self.assertIsNone(external_request.active_external_target("on", "4", "°C"))


if __name__ == "__main__":
    unittest.main()
