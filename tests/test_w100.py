"""W100 routing and 03:30 expiry tests without Home Assistant."""

import sys
import types
import unittest
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parents[1] / "custom_components" / "smart_heating"
package = types.ModuleType("smart_heating")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("smart_heating", package)
spec = spec_from_file_location("smart_heating.w100", ROOT / "w100.py")
w100 = module_from_spec(spec)
sys.modules[spec.name] = w100
spec.loader.exec_module(w100)


class W100Tests(unittest.TestCase):
    def test_reset_uses_next_0330_and_crosses_midnight(self):
        tz = timezone.utc
        self.assertEqual(datetime(2026, 12, 12, 3, 30, tzinfo=tz), w100.next_reset(datetime(2026, 12, 12, 1, 0, tzinfo=tz)))
        self.assertEqual(datetime(2026, 12, 13, 3, 30, tzinfo=tz), w100.next_reset(datetime(2026, 12, 12, 23, 0, tzinfo=tz)))
        self.assertEqual(datetime(2026, 12, 13, 3, 30, tzinfo=tz), w100.next_reset(datetime(2026, 12, 12, 4, 0, tzinfo=tz)))

    def test_session_can_target_all_or_selected_rooms_until_expiry(self):
        now = datetime(2026, 12, 12, 23, 0, tzinfo=timezone.utc)
        all_rooms = {"all_rooms": True, "expires_at": "2026-12-13T03:30:00+00:00"}
        selected = {"room_ids": ["office"], "expires_at": "2026-12-13T03:30:00+00:00"}
        self.assertTrue(w100.session_targets_room(all_rooms, "bedroom", now))
        self.assertTrue(w100.session_targets_room(selected, "office", now))
        self.assertFalse(w100.session_targets_room(selected, "bedroom", now))
        self.assertFalse(w100.session_targets_room(all_rooms, "office", datetime(2026, 12, 13, 3, 30, tzinfo=timezone.utc)))

    def test_multiple_w100_sources_can_hold_independent_room_targets(self):
        now = datetime(2026, 12, 12, 22, 0, tzinfo=timezone.utc)
        office = w100.make_temporary_session(None, "climate.w100_office", ["office"], 21.5, now)
        bedroom = w100.make_temporary_session(None, "input_number.w100_bedroom", ["bedroom"], 19.0, now)
        self.assertEqual("climate.w100_office", office["entity_id"])
        self.assertEqual(21.5, office["temperature"])
        self.assertTrue(w100.session_targets_room(office, "office", now))
        self.assertFalse(w100.session_targets_room(office, "bedroom", now))
        self.assertTrue(w100.session_targets_room(bedroom, "bedroom", now))
        self.assertFalse(w100.session_targets_room(bedroom, "office", now))

    def test_w100_value_overrides_the_current_profile_target_for_its_room(self):
        now = datetime(2026, 12, 12, 23, 0, tzinfo=timezone.utc)
        office = w100.make_temporary_session(None, "climate.w100_office", ["office"], 22.0, now)
        rooms = {"office": office}
        self.assertEqual(22.0, w100.temporary_target(19.0, "office", now, rooms))
        self.assertEqual(18.0, w100.temporary_target(18.0, "bedroom", now, rooms))
        after_reset = datetime(2026, 12, 13, 3, 30, tzinfo=timezone.utc)
        self.assertEqual(19.0, w100.temporary_target(19.0, "office", after_reset, rooms))

    def test_same_w100_can_route_to_multiple_rooms(self):
        now = datetime(2026, 12, 12, 22, 0, tzinfo=timezone.utc)
        session = w100.make_temporary_session(None, "climate.w100_shared", ["office", "bedroom"], 21.5, now)
        self.assertEqual(21.5, w100.temporary_target(19.0, "office", now, {"office": session}))
        self.assertEqual(21.5, w100.temporary_target(18.0, "bedroom", now, {"bedroom": session}))
        self.assertEqual(18.5, w100.temporary_target(18.5, "living_room", now, {"living_room": session}))

    def test_follow_up_change_restarts_duration_but_never_passes_daily_reset(self):
        now = datetime(2026, 12, 12, 23, 0, tzinfo=timezone.utc)
        first = w100.make_temporary_session(None, "climate.w100", ["office"], 21.0, now)
        later = w100.make_temporary_session(first, "climate.w100", ["office"], 22.0, datetime(2026, 12, 13, 1, 0, tzinfo=timezone.utc))
        self.assertEqual("2026-12-13T03:30:00+00:00", first["expires_at"])
        self.assertEqual("2026-12-13T03:00:00+00:00", later["expires_at"])
        self.assertEqual(22.0, later["temperature"])

    def test_duration_and_reset_clock_are_configurable_and_earliest_wins(self):
        now = datetime(2026, 12, 12, 22, 0, tzinfo=timezone.utc)
        expires_after_duration = w100.make_temporary_session(None, "climate.w100", ["office"], 21.0, now, 120, "03:30")
        expires_at_reset = w100.make_temporary_session(None, "climate.w100", ["office"], 21.0, now, 480, "03:30")
        self.assertEqual("2026-12-13T00:00:00+00:00", expires_after_duration["expires_at"])
        self.assertEqual("2026-12-13T03:30:00+00:00", expires_at_reset["expires_at"])

    def test_configured_reset_time_is_used(self):
        now = datetime(2026, 12, 12, 22, 0, tzinfo=timezone.utc)
        session = w100.make_temporary_session(None, "climate.w100", ["office"], 21.0, now, 480, "01:15")
        self.assertEqual("2026-12-13T01:15:00+00:00", session["expires_at"])

    def test_reset_uses_local_wall_clock_across_spring_dst(self):
        local = ZoneInfo("Europe/Berlin")
        now = datetime(2027, 3, 28, 1, 45, tzinfo=local)
        self.assertEqual(datetime(2027, 3, 28, 3, 30, tzinfo=local), w100.next_reset(now))

    def test_new_source_starts_a_fresh_window_and_invalid_session_is_ignored(self):
        now = datetime(2026, 12, 12, 23, 0, tzinfo=timezone.utc)
        first = w100.make_temporary_session(None, "climate.w100_a", [], 20.5, now)
        second = w100.make_temporary_session(first, "climate.w100_b", ["office"], 21.0, datetime(2026, 12, 13, 4, 0, tzinfo=timezone.utc))
        self.assertEqual("2026-12-13T06:00:00+00:00", second["expires_at"])
        malformed = {"all_rooms": True, "expires_at": "not-a-date"}
        self.assertFalse(w100.session_targets_room(malformed, "office", now))

    def test_changed_setpoint_ignores_sensor_noise_and_invalid_values(self):
        old = SimpleNamespace(state="20", attributes={"temperature": 20, "current_temperature": 19})
        new_sensor_noise = SimpleNamespace(state="20", attributes={"temperature": 20, "current_temperature": 19.5})
        new_setpoint = SimpleNamespace(state="20", attributes={"temperature": 20.5, "current_temperature": 19.5})
        self.assertIsNone(w100.changed_setpoint("climate.test_w100", old, new_sensor_noise))
        self.assertEqual(20.5, w100.changed_setpoint("climate.test_w100", old, new_setpoint))
        self.assertEqual(21.0, w100.changed_setpoint("input_number.heizung_temp_normal", old, SimpleNamespace(state="21", attributes={})))
        self.assertIsNone(w100.changed_setpoint("input_number.heizung_temp_normal", old, SimpleNamespace(state="unknown", attributes={})))


if __name__ == "__main__":
    unittest.main()


