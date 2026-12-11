"""Regression tests for critical backend bug fixes. Owner: Siddharth."""
from __future__ import annotations

import pytest

from backend.app.game.world import World, load_night, random_night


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
