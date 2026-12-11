"""Regression tests for critical backend bug fixes. Owner: Siddharth."""
from __future__ import annotations

import pytest

from backend.app.game.world import World, load_night, random_night
from backend.app.session import Session


def test_bug1_pump_overflow_does_not_double_count_water():
    """PUMP overflow water belongs only on PUMP-TANK-1 (120 L/min); PUMP-PUMP-1 has rated_lpm 0."""
    w = World(load_night("level3"))
    # Advance to 01:30 (step 30), when PUMP overflow E2 starts, and collect 6 overflow intervals
    overflow_water = []
    pump_devs_at_start = None
    for _ in range(36):  # steps 0..35 -> steps 30..35 are 6 overflow intervals
        t = w.step()
        if t["step"] >= 30:
            pump_z = next(z for z in t["zones"] if z["zone_id"] == "PUMP")
            overflow_water.append(pump_z["water_l"])
            if pump_devs_at_start is None:
                pump_devs_at_start = {d["device_id"]: d for d in w.devices() if d["zone_id"] == "PUMP"}

    # Motor pump must have 0 flow; tank inlet must have 120 L/min
    assert pump_devs_at_start["PUMP-PUMP-1"]["flow_lpm"] == 0.0
    assert pump_devs_at_start["PUMP-TANK-1"]["flow_lpm"] == 120.0

    # Each 15-min interval ≈ 120 L/min * 15 min = 1800 L (within +/- 8% noise), not 3600 L
    for wl in overflow_water:
        assert 1200.0 <= wl <= 2400.0, f"single overflow interval out of range: {wl}"

    # 6 intervals ≈ 6 * 120 * 15 = 10,800 L (not double ~21,600 L)
    expected_6 = 6 * 120.0 * 15.0
    total_6 = sum(overflow_water)
    assert total_6 == pytest.approx(expected_6, rel=0.15), f"6-interval sum {total_6} vs {expected_6}"

    # Even if a custom night passes scalar flow_lpm alongside PUMP-PUMP-1, World must not double-count
    custom_night = load_night("level3")
    for ev in custom_night["events"]:
        if ev["zone_id"] == "PUMP":
            ev["effect"] = {"on": True, "flow_lpm": 120.0}
    wc = World(custom_night)
    for _ in range(31):
        tc = wc.step()
    pump_c = next(z for z in tc["zones"] if z["zone_id"] == "PUMP")
    assert 1200.0 <= pump_c["water_l"] <= 2400.0

    # Verify random_night PUMP overflow template also avoids double-counting
    for seed in range(50):
        rn = random_night(seed)
        pump_evs = [e for e in rn["events"] if e["zone_id"] == "PUMP" and e["scenario"] == "overflow"]
        if pump_evs:
            wr = World(rn)
            ev = pump_evs[0]
            # Step until active
            while True:
                tr = wr.step()
                if tr["clock"] == ev["at"]:
                    devs = {d["device_id"]: d for d in wr.devices() if d["zone_id"] == "PUMP"}
                    assert devs["PUMP-PUMP-1"]["flow_lpm"] == 0.0
                    assert devs["PUMP-TANK-1"]["flow_lpm"] == 120.0
                    pz = next(z for z in tr["zones"] if z["zone_id"] == "PUMP")
                    assert 1200.0 <= pz["water_l"] <= 2400.0
                    break
            break


def test_bug2_session_alert_state_per_metric_rookie_and_null():
    """Water alert survives a normal energy tick; clears when water clears; rookie has no alert_ids; normal is None."""

    class _WaterThenClearStream:
        def __init__(self):
            self.water_calls = 0

        def update(self, zone_id, metric, value, ctx):
            if zone_id == "WASH" and metric == "water":
                self.water_calls += 1
                if self.water_calls == 1:
                    return {
                        "expected": 0.0,
                        "residual": value,
                        "robust_z": 9.0,
                        "iforest": True,
                        "flag": True,
                        "new_alert": True,
                        "confidence": "high",
                        "label": "night_leak",
                    }
                if self.water_calls == 2:
                    # Leak continues on tick 2 (new_alert=False, flag=True)
                    return {
                        "expected": 0.0,
                        "residual": value,
                        "robust_z": 9.0,
                        "iforest": True,
                        "flag": True,
                        "new_alert": False,
                        "confidence": "high",
                        "label": "night_leak",
                    }
                # Tick 3: water clears
                return {
                    "expected": 0.0,
                    "residual": 0.0,
                    "robust_z": 0.0,
                    "iforest": False,
                    "flag": False,
                    "new_alert": False,
                    "confidence": None,
                    "label": None,
                }
            # All energy ticks (including WASH energy) are normal
            return {
                "expected": 0.1,
                "residual": 0.0,
                "robust_z": 0.0,
                "iforest": False,
                "flag": False,
                "new_alert": False,
                "confidence": None,
                "label": None,
            }

    class _FakeDet:
        def stream(self):
            return _WaterThenClearStream()

    # Assisted mode: water alert appears on tick 1, survives tick 2 normal energy, clears on tick 3
    s = Session(load_night("level3"), mode="assisted", detector=_FakeDet())
    msgs1 = s.tick()
    tick1 = msgs1[0]
    wash1 = next(z for z in tick1["zones"] if z["zone_id"] == "WASH")
    c1a1 = next(z for z in tick1["zones"] if z["zone_id"] == "C1A")
    assert wash1["alert_id"] is not None and wash1["alert_id"].startswith("A")
    assert c1a1["alert_id"] is None  # never ""
    assert any(m["type"] == "alert" and m["zone_id"] == "WASH" and m["metric"] == "water" for m in msgs1[1:])

    msgs2 = s.tick()
    wash2 = next(z for z in msgs2[0]["zones"] if z["zone_id"] == "WASH")
    assert wash2["alert_id"] == wash1["alert_id"], "water alert was wiped by normal energy tick"

    msgs3 = s.tick()
    wash3 = next(z for z in msgs3[0]["zones"] if z["zone_id"] == "WASH")
    assert wash3["alert_id"] is None, "water alert did not clear when water flag turned off"

    # Rookie mode: no alert messages AND no alert_id on any zone
    sr = Session(load_night("level3"), mode="rookie", detector=_FakeDet())
    rm1 = sr.tick()
    assert len(rm1) == 1 and rm1[0]["type"] == "tick"
    assert all(z["alert_id"] is None for z in rm1[0]["zones"])
    rm2 = sr.tick()
    assert all(z["alert_id"] is None for z in rm2[0]["zones"])

