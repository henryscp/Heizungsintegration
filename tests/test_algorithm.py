"""Pure controller tests, independent of a Home Assistant instance."""

import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

_spec = spec_from_file_location("heating_algorithm", Path(__file__).parents[1] / "custom_components" / "smart_heating" / "algorithm.py")
_algorithm = module_from_spec(_spec)
sys.modules[_spec.name] = _algorithm
_spec.loader.exec_module(_algorithm)
LearningState, actuator_target, decide, learn, should_preheat = _algorithm.LearningState, _algorithm.actuator_target, _algorithm.decide, _algorithm.learn, _algorithm.should_preheat


class AlgorithmTests(unittest.TestCase):
    def test_idle_uses_safe_temperature_unless_a_manual_target_is_active(self):
        self.assertEqual(17.0, actuator_target(21.0, False, 17.0))
        self.assertEqual(21.0, actuator_target(21.0, False, 17.0, manual_override=True))
        self.assertEqual(17.0, actuator_target(21.0, False, 17.0, manual_override=True, safety_blocked=True))

    def test_explicit_thermostat_off_is_never_overwritten(self):
        self.assertIsNone(actuator_target(21.0, True, 17.0, thermostat_off=True))

    def test_demand_starts_below_hysteresis_band(self):
        result = decide(18.0, 20.0, 0.3, LearningState(residual_c=0), 1.0)
        self.assertTrue(result.demand)
        self.assertEqual("below_target", result.reason)

    def test_residual_heat_reduces_effective_target(self):
        result = decide(19.8, 20.0, 0.2, LearningState(residual_c=0.5, residual_samples=3), 1.0)
        self.assertFalse(result.demand)
        self.assertEqual(0.5, result.predicted_overshoot)

    def test_unready_residual_uses_conservative_fallback(self):
        result = decide(19.8, 20.0, 0.2, LearningState(residual_c=1.5, residual_samples=2), 1.0)
        self.assertEqual(0.2, result.predicted_overshoot)

    def test_overshoot_learning_uses_idle_rise(self):
        state = LearningState(last_temp=20.0, last_sample_at=datetime(2026, 12, 11, tzinfo=timezone.utc), last_heating=False)
        learn(state, 20.4, state.last_sample_at + timedelta(minutes=10), heating=False)
        self.assertGreater(state.residual_c, 0.2)
        self.assertEqual(1, state.samples)
        self.assertEqual(1, state.residual_samples)

    def test_warmup_learning_ignores_sensor_drop(self):
        state = LearningState(last_temp=20.0, last_sample_at=datetime(2026, 12, 11, tzinfo=timezone.utc), last_heating=True)
        learn(state, 19.8, state.last_sample_at + timedelta(minutes=10), heating=True)
        self.assertEqual(1.0, state.warmup_c_per_hour)
        self.assertEqual(0, state.samples)

    def test_short_coordinator_updates_do_not_move_learning_anchor(self):
        state = LearningState()
        start = datetime(2026, 12, 11, tzinfo=timezone.utc)
        learn(state, 20.0, start, heating=True)
        learn(state, 20.1, start + timedelta(seconds=30), heating=True)
        self.assertEqual(start, state.last_sample_at)
        self.assertEqual(0, state.samples)
        learn(state, 20.3, start + timedelta(minutes=5), heating=True)
        self.assertEqual(1, state.warmup_samples)
        self.assertEqual(1, state.samples)

    def test_learning_resets_when_interval_is_not_eligible(self):
        state = LearningState()
        start = datetime(2026, 12, 11, tzinfo=timezone.utc)
        learn(state, 20.0, start, heating=True)
        learn(state, 20.5, start + timedelta(minutes=6), heating=True, eligible=False)
        self.assertIsNone(state.last_sample_at)
        learn(state, 20.6, start + timedelta(minutes=7), heating=True)
        self.assertEqual(0, state.samples)

    def test_learning_restarts_sample_after_heat_state_transition(self):
        state = LearningState()
        start = datetime(2026, 12, 11, tzinfo=timezone.utc)
        learn(state, 20.0, start, heating=True)
        learn(state, 20.2, start + timedelta(minutes=5), heating=False)
        self.assertEqual(0, state.samples)
        self.assertEqual(1, state.rejected_samples)
        learn(state, 20.3, start + timedelta(minutes=10), heating=False)
        self.assertEqual(1, state.residual_samples)

    def test_schedule_preheat_uses_learned_warmup_rate_and_cap(self):
        self.assertTrue(should_preheat(18.0, 20.0, 0.0, 1.0, 3600, 2.0))
        self.assertFalse(should_preheat(18.0, 20.0, 0.0, 1.0, 3600, 0.5))
        self.assertFalse(should_preheat(19.0, 20.0, 0.0, 2.0, 3600, 2.0))


if __name__ == "__main__":
    unittest.main()

