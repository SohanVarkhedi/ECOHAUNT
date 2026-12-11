"""Regression test for analytics.rl_agent's batch-scoring fast path (_ZoneObserver): it must
produce the exact same episode outcome as scoring every (zone, metric) live, one row at a
time, through Detector.stream() for the whole night -- the fast path is purely a performance
optimization and must never change what the warden sees or scores.

Caught a real bug once: World.apply_action mitigates a fault event's *whole* device list, and
an event's devices can span both metrics of a zone (e.g. PUMP's overflow event:
["PUMP-PUMP-1" (energy), "PUMP-TANK-1" (water)]), so fixing one metric's device can silently
zero the other metric's reading too. The fast path has to invalidate its cached "nothing is
ever fixed" trace for both metrics of a zone when either one gets fixed, not just the metric
the fix targeted.
"""
import random

from ..analytics import rl_agent as rl
from ..models.detector import Detector
from backend.app.game.world import World, random_night

SEEDS = range(5000, 5020)  # 20 held-out seeds


class _AlwaysLiveObserver(rl._ZoneObserver):
    """Reference implementation: every (zone, metric) is scored live (Detector.stream(), one
    row at a time) for the whole night, exactly like the pre-optimization code did."""

    def __init__(self, det, night):
        super().__init__(det, night)
        for z in rl.METER_ZONES:
            for metric in ("energy", "water"):
                self.mitigated.add((z, metric))


def _run(seed: int, det: Detector, observer_cls, policy: str) -> tuple:
    night = random_night(seed)
    world = World(night)
    obs = observer_cls(det, night)
    warden_zone = "CABIN"
    rng = random.Random(seed)
    total_reward = 0.0
    while True:
        try:
            t = world.step()
        except StopIteration:
            break
        step = t["step"]
        obs.observe(t)
        if policy == "random":
            action = rng.choice(rl.ACTIONS)
        else:
            worst_zone = max(rl.METER_ZONES, key=lambda z: rl.CONF_CODE.get(obs.confidence.get(z), 0))
            if rl.CONF_CODE.get(obs.confidence.get(worst_zone), 0) == 0:
                action = "inspect"
            elif warden_zone == worst_zone:
                action = "fix"
            else:
                action = f"goto_{worst_zone}"
        reward, warden_zone = rl._apply_action(world, action, warden_zone, obs, step, [], [])
        total_reward += reward
    sc = world.score()
    return round(total_reward, 2), sc["points"], sc["inr_saved"]


def _check(policy: str) -> None:
    det = Detector.load()
    for seed in SEEDS:
        fast = _run(seed, det, rl._ZoneObserver, policy)
        live = _run(seed, det, _AlwaysLiveObserver, policy)
        assert fast == live, f"seed {seed} ({policy}): fast path {fast} != live {live}"


def test_batch_scoring_matches_live_scoring_greedy():
    _check("greedy")


def test_batch_scoring_matches_live_scoring_random():
    _check("random")
