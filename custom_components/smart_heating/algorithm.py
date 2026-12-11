"""Small, bounded room demand controller with conservative online learning."""

from dataclasses import dataclass
from datetime import datetime


@dataclass
class LearningState:
    warmup_c_per_hour: float = 1.0
    residual_c: float = 0.2
    samples: int = 0
    last_sample_at: datetime | None = None
    last_temp: float | None = None


@dataclass
class Decision:
    demand: bool
    target: float
    reason: str
    predicted_overshoot: float


def decide(
    current: float,
    target: float,
    hysteresis: float,
    learning: LearningState,
    overshoot_limit: float,
) -> Decision:
    """Use a hysteresis band and reduce target early when residual heat predicts overshoot."""
    predicted = max(0.0, min(overshoot_limit, learning.residual_c))
    effective_target = target - predicted
    if current <= effective_target - hysteresis:
        return Decision(True, target, "below_target", predicted)
    if current >= effective_target + hysteresis:
        return Decision(False, target, "at_or_above_target", predicted)
    return Decision(current < effective_target, target, "within_hysteresis", predicted)


def learn(learning: LearningState, temperature: float, now: datetime, heating: bool) -> None:
    """Update warm-up and post-stop residual estimates from valid time-separated samples."""
    if learning.last_temp is not None and learning.last_sample_at is not None:
        hours = (now - learning.last_sample_at).total_seconds() / 3600
        delta = temperature - learning.last_temp
        if 1 / 12 <= hours <= 3 and abs(delta) <= 3:
            if heating and delta > 0:
                rate = max(0.05, min(4.0, delta / hours))
                learning.warmup_c_per_hour = _ewma(learning.warmup_c_per_hour, rate, 0.15)
                learning.samples += 1
            elif not heating and delta > 0:
                learning.residual_c = _ewma(learning.residual_c, min(1.5, delta), 0.1)
                learning.samples += 1
    learning.last_temp = temperature
    learning.last_sample_at = now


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

