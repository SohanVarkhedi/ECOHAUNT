"""Plays Level 1 headless with perfect actions. Owner: Siddharth. Sohan runs it before merging any model change.

Asserts: >= 1 'high' alert on the planted fault zone, no 'high' alert on the genuine-trap zone,
max points in the report. Skips until World and Detector are real.
"""
import pytest

from backend.app.game.world import World, load_night
from data_engine.models.detector import Detector


def test_level1_perfect_play():
    night = load_night("level1")
    w = World(night)
    try:
        w.step()
    except NotImplementedError:
        pytest.skip("World not implemented yet")
    det = Detector.load()
    if det.version == "stub":
        pytest.skip("Detector not trained yet (make train)")
    w = World(night)
    stream = det.stream()
    faults = {e["zone_id"]: e for e in night["events"] if e["scenario"] != "genuine"}
    traps = {e["zone_id"] for e in night["events"] if e["scenario"] == "genuine"}
    high_zones = set()
    while True:
        try:
            t = w.step()
        except StopIteration:
            break
        ctx = {k: t[k] for k in ("hour", "day_type", "outdoor_temp_c")} | {"clock": t["clock"]}
        for z in t["zones"]:
            r = stream.update(z["zone_id"], "energy", z["energy_kwh"], ctx | {"occupancy": z["occupancy"], "scheduled": z["scheduled"]})
            if r["new_alert"] and r["confidence"] == "high":
                high_zones.add(z["zone_id"])
                ev = faults.get(z["zone_id"])
                if ev:
                    for d in ev["device_ids"]:
                        w.apply_action(d, ev["best_action"])
    assert set(faults) & high_zones, "planted fault never raised a high alert"
    assert not (traps & high_zones), "genuine trap raised a high alert"
    rep = w.report()
    assert rep["totals"]["points"] == rep["totals"]["max_points"]
