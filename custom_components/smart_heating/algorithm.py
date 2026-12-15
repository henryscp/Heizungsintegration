"""Small, bounded room demand controller with conservative online learning."""

from dataclasses import dataclass
from datetime import datetime


@dataclass
class LearningState:
    warmup_c_per_hour: float = 1.0
    residual_c: float = 0.2
    samples: int = 0
    warmup_samples: int = 0
    residual_samples: int = 0
    rejected_samples: int = 0
    last_sample_at: datetime | None = None
    last_temp: float | None = None
    last_heating: bool | None = None

    @property
    def warmup_ready(self) -> bool:
        return self.warmup_samples >= 3

    @property
    def residual_ready(self) -> bool:
        return self.residual_samples >= 3

    @property
    def warmup_quality(self) -> str:
        return _quality(self.warmup_samples)

    @property
    def residual_quality(self) -> str:
        return _quality(self.residual_samples)

    def reset_anchor(self) -> None:
        """Prevent a sample from spanning an invalid or uncontrolled interval."""
        self.last_sample_at = None
        self.last_temp = None
        self.last_heating = None


@dataclass
class Decision:
    demand: bool
    target: float
    reason: str
    predicted_overshoot: float


def actuator_target(
    target: float,
    demand: bool,
    idle_temperature: float,
    *,
    manual_override: bool = False,
    safety_blocked: bool = False,
    thermostat_off: bool = False,
) -> float | None:
    """Choose a thermostat target without clobbering user intent or waking it from off."""
    if thermostat_off:
        return None
    if manual_override and not safety_blocked:
        return target
    return target if demand else idle_temperature


def decide(
    current: float,
    target: float,
    hysteresis: float,
    learning: LearningState,
    overshoot_limit: float,
) -> Decision:
    """Use a hysteresis band and reduce target early when residual heat predicts overshoot."""
    residual = learning.residual_c if learning.residual_ready else 0.2
    predicted = max(0.0, min(overshoot_limit, residual))
    effective_target = target - predicted
    if current <= effective_target - hysteresis:
        return Decision(True, target, "below_target", predicted)
    if current >= effective_target + hysteresis:
        return Decision(False, target, "at_or_above_target", predicted)
    return Decision(current < effective_target, target, "within_hysteresis", predicted)


def learn(
    learning: LearningState,
    temperature: float,
    now: datetime,
    heating: bool,
    *,
    eligible: bool = True,
) -> bool:
    """Learn from stable five-minute windows and ignore unsafe or mixed intervals."""
    if not eligible:
        learning.reset_anchor()
        return False
    if learning.last_temp is None or learning.last_sample_at is None:
        learning.last_temp = temperature
        learning.last_sample_at = now
        learning.last_heating = heating
        return False

    try:
        seconds = (now - learning.last_sample_at).total_seconds()
    except TypeError:
        learning.reset_anchor()
        return False
    if seconds < 300:
        # Keep the original anchor so the 30-second coordinator loop can reach 5 min.
        return False
    if seconds > 10800 or heating != learning.last_heating:
        learning.rejected_samples += 1
        learning.last_temp = temperature
        learning.last_sample_at = now
        learning.last_heating = heating
        return False

    hours = seconds / 3600
    delta = temperature - learning.last_temp
    sampled = False
    if abs(delta) <= 3:
        if heating and delta > 0:
            rate = max(0.05, min(4.0, delta / hours))
            learning.warmup_c_per_hour = _ewma(learning.warmup_c_per_hour, rate, 0.15)
            learning.warmup_samples += 1
            learning.samples += 1
            sampled = True
        elif not heating and delta > 0:
            learning.residual_c = _ewma(learning.residual_c, min(1.5, delta), 0.1)
            learning.residual_samples += 1
            learning.samples += 1
            sampled = True
    else:
        learning.rejected_samples += 1

    learning.last_temp = temperature
    learning.last_sample_at = now
    learning.last_heating = heating
    return sampled


def should_preheat(
    current: float,
    target: float,
    residual: float,
    warmup_c_per_hour: float,
    seconds_until_schedule: float,
    maximum_hours: float,
) -> bool:
    """Start only when learned warm-up time reaches the next schedule edge."""
    gap = max(0.0, target - residual - current)
    estimated_seconds = gap / max(0.05, warmup_c_per_hour) * 3600
    return 0 < seconds_until_schedule <= maximum_hours * 3600 and seconds_until_schedule <= estimated_seconds


def _ewma(previous: float, sample: float, alpha: float) -> float:
    return max(0.0, min(4.0, previous * (1 - alpha) + sample * alpha))


def _quality(samples: int) -> str:
    if samples < 3:
        return "insufficient"
    if samples < 10:
        return "developing"
    return "many_observations"

