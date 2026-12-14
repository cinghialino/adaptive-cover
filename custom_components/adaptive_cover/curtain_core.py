"""Pure decision rules for measured-light, sideways-opening curtains."""
from dataclasses import dataclass
from datetime import time

@dataclass(frozen=True)
class Decision:
    target: int | None
    reason: str
    immediate: bool = False


def decide(*, clock, sun, position, daylight_target, daylight_age, lux_valid,
           opening_presence, security, occupancy, paused, morning=time(8),
           start=time(8, 45), morning_position=10, night_position=15):
    if paused:
        return Decision(None, "paused")
    if security and occupancy is False:
        return Decision(0, "security", True)
    if morning <= clock < start:
        return Decision(morning_position, "morning", True)
    if sun == "below_horizon":
        return Decision(night_position if position > 20 else None, "night", True)
    if sun != "above_horizon" or clock < start:
        return Decision(None, "outside_schedule")
    if not lux_valid or daylight_target is None:
        return Decision(None, "light_unavailable")
    target = int(daylight_target)
    if not 0 <= target <= 100:
        return Decision(None, "invalid_target")
    if target > position and not opening_presence:
        return Decision(None, "opening_requires_presence")
    if daylight_age < (300 if target > position else 60):
        return Decision(None, "waiting_for_stable_light")
    return Decision(target, "daylight")
