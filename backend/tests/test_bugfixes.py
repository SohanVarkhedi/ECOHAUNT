"""Regression tests for critical backend bug fixes. Owner: Siddharth."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from fastapi.testclient import TestClient

from backend.app import db, main, recommend
from backend.app.config import FIXTURES, ROOT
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


@pytest.mark.parametrize("action", ["switch_off", "set_timer", "report_maintenance", "leave_on"])
def test_bug3_savings_plus_wasted_equals_baseline_energy_and_water(action):
    """kwh_saved + kwh_wasted == baseline_if_nobody (same for litres) for every action type."""
    # Energy fault (Level 1: C1B-LIGHT-1 + C1B-FAN-1 starts at 19:30 / step 6)
    w1 = World(load_night("level1"))
    acted = False
    while True:
        try:
            t = w1.step()
        except StopIteration:
            break
        if t["clock"] == "20:00" and not acted:
            w1.apply_action("C1B-LIGHT-1", action)
            acted = True
    rep1 = w1.report()
    assert round(rep1["totals"]["kwh_saved"] + w1._kwh_wasted, 2) == pytest.approx(
        rep1["baseline_if_nobody"]["kwh"], abs=0.02
    )
    assert round(rep1["totals"]["l_saved"] + w1._l_wasted, 1) == pytest.approx(
        rep1["baseline_if_nobody"]["l"], abs=0.2
    )

    # Water + energy faults (Level 3: WASH night_leak at 00:00, PUMP overflow at 01:30)
    w3 = World(load_night("level3"))
    acted_wash = False
    acted_pump = False
    while True:
        try:
            t = w3.step()
        except StopIteration:
            break
        if t["clock"] == "00:15" and not acted_wash:
            w3.apply_action("WASH-CISTERN-1", action)
            acted_wash = True
        if t["clock"] == "01:45" and not acted_pump:
            w3.apply_action("PUMP-PUMP-1", action)
            acted_pump = True
    rep3 = w3.report()
    assert round(rep3["totals"]["kwh_saved"] + w3._kwh_wasted, 2) == pytest.approx(
        rep3["baseline_if_nobody"]["kwh"], abs=0.02
    )
    assert round(rep3["totals"]["l_saved"] + w3._l_wasted, 1) == pytest.approx(
        rep3["baseline_if_nobody"]["l"], abs=0.2
    )


def test_bug3_report_maintenance_stops_after_one_full_step():
    """report_maintenance at step 24 (00:00) still leaks during step 25 (00:15), then stops at step 26 (00:30)."""
    w = World(load_night("level3"))
    for _ in range(25):  # steps 0..24 -> clock 00:00
        t = w.step()
    assert t["clock"] == "00:00"
    w.apply_action("WASH-CISTERN-1", "report_maintenance")

    # Step 25 (00:15): 1 full step of maintenance delay — leak is still active
    t_delay = w.step()
    assert t_delay["clock"] == "00:15"
    wash_delay = next(z for z in t_delay["zones"] if z["zone_id"] == "WASH")
    assert wash_delay["water_l"] > 50.0, "maintenance stopped immediately instead of after 1 full step"

    # Step 26 (00:30): maintenance has now taken effect — leak stopped
    t_fixed = w.step()
    assert t_fixed["clock"] == "00:30"
    wash_fixed = next(z for z in t_fixed["zones"] if z["zone_id"] == "WASH")
    assert wash_fixed["water_l"] == 0.0


def test_bug4_leaderboard_exploit_and_false_alarms(tmp_path: Path, monkeypatch):
    """Repeated leave_on / already-fixed actions score 0 and don't inflate leaderboard; false alarms lower score."""
    db_file = tmp_path / "greencampus.db"
    con = sqlite3.connect(db_file)
    con.executescript((ROOT / "contracts" / "schema.sql").read_text(encoding="utf-8"))
    con.commit()
    con.close()
    monkeypatch.setattr(db, "DB_PATH", db_file)

    s = Session(load_night("level1"), mode="assisted", player="Tester")
    # Advance to 19:30 (step 6), when E1 (C1B fault) and E2 (LAB genuine) are both active
    for _ in range(7):
        s.tick()

    # 1. Fix E1 once -> +1.0 point
    o_fix = s.act("C1B-LIGHT-1", "switch_off")
    assert o_fix["result"] == "fixed_right"
    assert o_fix["points"] == 1.0
    score_after_fix = s.world.score()["points"]
    assert score_after_fix == 1.0

    # 2. Repeat switch_off on E1 (same device and sibling device) -> scores 0, doesn't inflate score or leaderboard
    for did in ["C1B-LIGHT-1", "C1B-FAN-1", "C1B-LIGHT-1"]:
        o_rep = s.act(did, "switch_off")
        assert o_rep["points"] == 0.0
    assert s.world.score()["points"] == 1.0

    # 3. 10 repeated leave_on actions on normal device (no event) AND on genuine E2 -> never raises total beyond 1st E2 score
    for _ in range(10):
        o_norm = s.act("C1A-LIGHT-1", "leave_on")
        assert o_norm["points"] == 0.0
    assert s.world.score()["points"] == 1.0

    o_gen1 = s.act("LAB-LIGHT-1", "leave_on")
    assert o_gen1["points"] == 1.0
    for _ in range(10):
        o_gen_rep = s.act("LAB-LIGHT-1", "leave_on")
        assert o_gen_rep["points"] == 0.0

    pts_before_false_alarm = s.world.score()["points"]
    assert pts_before_false_alarm == 2.0
    lb_before = db.get_leaderboard(night_id="level1", db_path=db_file)
    assert lb_before[0]["points"] == 2.0

    # 4. One extra false alarm on a device with no event -> lowers score(), report(), and leaderboard!
    o_fa = s.act("C1A-LIGHT-1", "switch_off")
    assert o_fa["result"] == "false_alarm"
    assert o_fa["points"] < 0.0
    assert s.world.score()["points"] < pts_before_false_alarm
    rep = s.world.report()
    assert rep["totals"]["points"] < rep["totals"]["max_points"]
    assert any(it["result"] == "false_alarm" and it["zone_id"] == "C1A" for it in rep["items"])

    lb_after = db.get_leaderboard(night_id="level1", db_path=db_file)
    assert lb_after[0]["points"] < lb_before[0]["points"]
    assert lb_after[0]["points"] == s.world.score()["points"]


def test_bug5_level4_genuine_false_alarm_does_not_lock_e2_and_waste_matches_on_devices():
    """Wrong switch_off on AUDI-STAGE-1 during E1 must not lock it off for E2; waste only counts devices that are on."""
    w = World(load_night("level4"))
    # Step 0 (18:00): E1 (AUDI genuine: AUDI-STAGE-1, AUDI-SOUND-1) is active
    t0 = w.step()
    assert t0["clock"] == "18:00"
    o_fa = w.apply_action("AUDI-STAGE-1", "switch_off")
    assert o_fa["result"] == "false_alarm"

    # Next step during E1 (18:15): AUDI-STAGE-1 is off for E1, AUDI-SOUND-1 remains on
    t1 = w.step()
    assert t1["clock"] == "18:15"
    devs_e1 = {d["device_id"]: d for d in w.devices()}
    assert devs_e1["AUDI-STAGE-1"]["on"] is False
    assert devs_e1["AUDI-SOUND-1"]["on"] is True

    # Advance to 20:45 (step 11), when E2 (AUDI empty_but_powered: AUDI-AC-1 + AUDI-STAGE-1) starts
    wasted_before_e2 = 0.0
    t_e2 = None
    while True:
        t = w.step()
        if t["clock"] == "20:30":
            wasted_before_e2 = w._kwh_wasted
        if t["clock"] == "20:45":
            t_e2 = t
            break

    assert t_e2 is not None
    devs_e2 = {d["device_id"]: d for d in w.devices()}
    # AUDI-STAGE-1 must NOT stay locked off for E2
    assert devs_e2["AUDI-STAGE-1"]["on"] is True
    assert devs_e2["AUDI-STAGE-1"]["kw"] == pytest.approx(2.0)
    assert devs_e2["AUDI-AC-1"]["on"] is True
    assert devs_e2["AUDI-AC-1"]["kw"] == pytest.approx(9.0)

    # Waste added at 20:45 must equal sum of actual ON fault devices (AUDI E2: 11.0 kW + C1A E3: 1.8*1.45=2.61 kW)
    expected_step_kw = (
        devs_e2["AUDI-AC-1"]["kw"]
        + devs_e2["AUDI-STAGE-1"]["kw"]
        + devs_e2["C1A-AC-1"]["kw"]
    )
    assert (w._kwh_wasted - wasted_before_e2) == pytest.approx(expected_step_kw * 0.25, abs=1e-6)

    # Also verify directly that if a device IS locked off (e.g. via set_timer), waste only counts ON devices
    w2 = World(load_night("level4"))
    w2._device_locked_off.add("AUDI-STAGE-1")
    wasted_prev = 0.0
    for _ in range(12):  # up to step 11 (20:45)
        wasted_prev = w2._kwh_wasted
        t = w2.step()
    assert t["clock"] == "20:45"
    devs2 = {d["device_id"]: d for d in w2.devices()}
    assert devs2["AUDI-STAGE-1"]["on"] is False
    assert devs2["AUDI-STAGE-1"]["kw"] == 0.0
    # Only AUDI-AC-1 (9.0 kW) + C1A-AC-1 (2.61 kW) are actually on — AUDI-STAGE-1 (2.0 kW) must NOT be counted
    expected_locked_kw = devs2["AUDI-AC-1"]["kw"] + devs2["C1A-AC-1"]["kw"]
    assert (w2._kwh_wasted - wasted_prev) == pytest.approx(expected_locked_kw * 0.25, abs=1e-6)


def _make_seeded_db(tmp_path: Path) -> Path:
    import json

    db_file = tmp_path / "greencampus.db"
    con = sqlite3.connect(db_file)
    con.executescript((ROOT / "contracts" / "schema.sql").read_text(encoding="utf-8"))
    zones = json.loads((FIXTURES / "zones.json").read_text(encoding="utf-8"))
    for z in zones:
        m = z["map"]
        con.execute(
            "INSERT INTO zones VALUES (?, ?, ?, ?, ?, ?, ?)",
            (z["zone_id"], z["name"], ",".join(z["metrics"]), m["x"], m["y"], m["w"], m["h"]),
        )
        for d in z["devices"]:
            con.execute(
                "INSERT INTO devices VALUES (?, ?, ?, ?, ?, ?, ?)",
                (d["device_id"], z["zone_id"], d["kind"], d["label"], d["rated_kw"], d["rated_lpm"], int(d["always_on"])),
            )
    con.commit()
    con.close()
    return db_file


def test_med1_summary_uses_higher_metric_ratio_and_24h_inr_per_day(tmp_path: Path, monkeypatch):
    """Dual-metric zones use max actual/expected ratio; inr_per_day counts only open anomalies in last 24h."""
    db_file = _make_seeded_db(tmp_path)
    con = sqlite3.connect(db_file)
    # WASH has BOTH water (huge leak: 120 L vs expected ~10) and energy (normal: 0.05 vs ~0.05) at same latest ts.
    # Insert water BEFORE energy so sort_values('ts').iloc[-1] would previously pick energy!
    con.executemany(
        "INSERT INTO readings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("2026-11-10T02:15", "WASH", "water", 120.0, "L", 0, 0, 0, "weekday", 2, 20.0),
            ("2026-11-10T02:15", "WASH", "energy", 0.05, "kWh", 0, 0, 0, "weekday", 2, 20.0),
            ("2026-11-10T02:15", "LAB", "energy", 1.2, "kWh", 0, 0, 0, "weekday", 2, 20.0),
        ],
    )
    con.commit()
    con.close()

    # Fake detector returning deterministic expected values: WASH energy 0.05 (ratio 1.0), WASH water 10.0 (ratio 12.0)
    class _Det:
        def score_frame(self, df):
            out = df.copy()
            exp = []
            for r in out.itertuples(index=False):
                if r.zone_id == "WASH" and r.metric == "water":
                    exp.append(10.0)
                elif r.zone_id == "WASH" and r.metric == "energy":
                    exp.append(0.05)
                else:
                    exp.append(0.2)
            out["expected"] = exp
            return out

    db.upsert_anomalies(
        [
            # Old anomaly from 10 days ago — must NOT be counted in last-24h inr_per_day!
            {
                "anomaly_id": "A_OLD",
                "ts": "2026-10-30T02:00",
                "zone_id": "LAB",
                "metric": "energy",
                "actual": 100.0,
                "expected": 0.2,
                "robust_z": 20.0,
                "iforest": True,
                "confidence": "high",
                "label": "phantom_load",
                "explanation": "old",
                "acknowledged": False,
            },
            # Recent anomaly inside last 24h: excess = 10.0 kWh -> 73.0 INR
            {
                "anomaly_id": "A_NEW",
                "ts": "2026-11-10T01:00",
                "zone_id": "LAB",
                "metric": "energy",
                "actual": 10.2,
                "expected": 0.2,
                "robust_z": 10.0,
                "iforest": True,
                "confidence": "high",
                "label": "phantom_load",
                "explanation": "recent",
                "acknowledged": False,
            },
        ],
        db_path=db_file,
    )

    monkeypatch.setattr(main, "DB_PATH", db_file)
    monkeypatch.setattr(main, "_DETECTOR", _Det())
    client = TestClient(main.app)
    res = client.get("/api/summary").json()

    wash = next(z for z in res["zones"] if z["zone_id"] == "WASH")
    assert wash["ratio"] == pytest.approx(12.0, abs=0.1), f"expected water ratio 12.0, got {wash['ratio']}"

    lab_pri = next(p for p in res["priority"] if p["zone_id"] == "LAB")
    assert lab_pri["inr_per_day"] == pytest.approx(73.0, abs=0.5), f"old anomaly leaked into inr_per_day: {lab_pri}"


def test_med2_recommendations_per_event_annualization_and_water_litres(tmp_path: Path):
    """Recommendations average excess per occurrence before multiplying by events_per_year and include 'l' for water."""
    db_file = _make_seeded_db(tmp_path)
    # 4 separate weekly occurrences of LAB phantom_load, each with 10 kWh excess (40 kWh total across 4 events)
    # + 2 separate occurrences of WASH night_leak, each with 500 L excess (1000 L total across 2 events)
    db.upsert_anomalies(
        [
            {
                "anomaly_id": f"AL{i}",
                "ts": f"2026-10-{1 + i * 7:02d}T21:00",
                "zone_id": "LAB",
                "metric": "energy",
                "actual": 10.2,
                "expected": 0.2,
                "robust_z": 12.0,
                "iforest": True,
                "confidence": "high",
                "label": "phantom_load",
                "explanation": "lab phantom",
                "acknowledged": False,
            }
            for i in range(4)
        ]
        + [
            {
                "anomaly_id": f"AW{i}",
                "ts": f"2026-10-{2 + i * 7:02d}T02:00",
                "zone_id": "WASH",
                "metric": "water",
                "actual": 510.0,
                "expected": 10.0,
                "robust_z": 9.0,
                "iforest": True,
                "confidence": "high",
                "label": "night_leak",
                "explanation": "wash leak",
                "acknowledged": False,
            }
            for i in range(2)
        ],
        db_path=db_file,
    )

    recs = recommend.recommendations(db_path=db_file, out_dir=tmp_path)
    lab = next(r for r in recs if r["zone_id"] == "LAB" and r["label"] == "phantom_load")
    # Total observed excess = 40 kWh across 4 occurrences; per-event average = 10 kWh (must match 1-event estimate, NOT 4x!)
    assert lab["observed_excess"]["kwh"] == pytest.approx(40.0, abs=0.1)
    from data_engine.analytics.montecarlo import savings_range

    one_event_est = savings_range({"metric": "energy", "actual": 10.0, "expected": 0.0, "label": "phantom_load"}, seed=1)
    assert lab["estimated_annual"]["kwh"]["p50"] == pytest.approx(one_event_est["kwh"]["p50"], rel=0.15)

    wash = next(r for r in recs if r["zone_id"] == "WASH" and r["label"] == "night_leak")
    assert "l" in wash["estimated_annual"], "water recommendation missing 'l' range in estimated_annual"
    assert {"p10", "p50", "p90"} <= set(wash["estimated_annual"]["l"].keys())
    one_leak_est = savings_range({"metric": "water", "actual": 500.0, "expected": 0.0, "label": "night_leak"}, seed=2)
    assert wash["estimated_annual"]["l"]["p50"] == pytest.approx(one_leak_est["l"]["p50"], rel=0.15)


def test_med3_empty_db_queries_return_empty_never_fixtures(tmp_path: Path, monkeypatch):
    """When DB exists (and no anomalies.json), empty query results return [] / empty summary, never fixtures."""
    db_file = _make_seeded_db(tmp_path)  # zones/devices exist; readings, anomalies, decisions are empty
    empty_out = tmp_path / "empty_out"
    empty_out.mkdir()
    monkeypatch.setattr(main, "DB_PATH", db_file)
    monkeypatch.setattr(main, "OUT", empty_out)
    client = TestClient(main.app)

    assert client.get("/api/readings?zone_id=C1A&metric=energy&start=2099-01-01").json() == []
    assert client.get("/api/anomalies?zone_id=C1B").json() == []
    assert client.get("/api/recommendations").json() == []
    assert client.get("/api/leaderboard?night_id=level3").json() == []

    summ = client.get("/api/summary").json()
    assert summ["kpis"]["kwh_today"] == 0.0
    assert summ["kpis"]["open_alerts"] == 0
    assert summ["priority"] == []

    # When DB file (and anomalies.json) are genuinely missing, fixture fallback still works
    missing_db = tmp_path / "does_not_exist.db"
    monkeypatch.setattr(main, "DB_PATH", missing_db)
    assert len(client.get("/api/anomalies").json()) > 0
    assert len(client.get("/api/leaderboard").json()) > 0


def test_med4_console_feed_actual_delta_kw_and_post_action_zone_update():
    """Console feed reports actual kW switched off; zone_update reports post-action energy_kwh."""
    client = TestClient(main.app)
    sid = client.post("/api/sessions", json={"level_id": "level1", "mode": "assisted", "player": "W"}).json()["session_id"]
    sess = main.sessions.SESSIONS[sid]
    # Advance session to 19:30 (step 6), when C1B-LIGHT-1 (0.36 kW) + C1B-FAN-1 (0.30 kW) = 0.66 kW are ON
    for _ in range(7):
        sess.tick()
    assert sess._last_zone_state["C1B"]["energy_kwh"] > 0.1

    with client.websocket_connect("/ws/console") as cws:
        with client.websocket_connect(f"/ws/session/{sid}") as sws:
            sws.receive_json()  # initial tick
            sws.send_json({"type": "action", "device_id": "C1B-LIGHT-1", "action": "switch_off"})
            # Wait for outcome on session WS
            for _ in range(3):
                m = sws.receive_json()
                if m["type"] == "outcome":
                    break
            feed = cws.receive_json()
            zupd = cws.receive_json()

    assert feed["type"] == "feed"
    assert feed["zone_id"] == "C1B"
    # C1B-LIGHT-1 (0.36 kW) + C1B-FAN-1 (0.30 kW) switched off -> delta_kw == -0.66 (NOT -kwh_saved/4.0!)
    assert feed["delta_kw"] == pytest.approx(-0.66, abs=0.01)

    assert zupd["type"] == "zone_update"
    assert zupd["zone_id"] == "C1B"
    # Post-action: both C1B devices are now off -> energy_kwh == 0.0 (not stale pre-action ~0.165!)
    assert zupd["energy_kwh"] == 0.0
    assert zupd["status"] == "normal"


def test_med5_water_outcome_reports_litres_and_false_alarm_zero_estimated():
    """Water actions report litres saved (not 0.0 kWh); false alarms show 0 estimated annual savings."""
    w3 = World(load_night("level3"))
    for _ in range(25):  # reach 00:00 (step 24), WASH-CISTERN-1 leak active
        w3.step()

    o_sw = w3.apply_action("WASH-CISTERN-1", "switch_off")
    assert o_sw["l_saved"] > 0
    assert "0.0 kWh" not in o_sw["message"]
    assert "L" in o_sw["message"]
    assert f"{o_sw['l_saved']:,.0f} L" in o_sw["message"]

    # report_maintenance on water-only leak also omits 0.0 kWh
    w3m = World(load_night("level3"))
    for _ in range(25):
        w3m.step()
    o_rm = w3m.apply_action("WASH-CISTERN-1", "report_maintenance")
    assert o_rm["l_saved"] > 0
    assert "0.0 kWh" not in o_rm["message"]
    assert f"{o_rm['l_saved']:,.0f} L" in o_rm["message"]

    # False alarm must show 0 estimated annual savings (no 2.0 kWh floor)
    w1 = World(load_night("level1"))
    w1.step()
    o_fa = w1.apply_action("C1A-LIGHT-1", "switch_off")
    assert o_fa["result"] == "false_alarm"
    assert o_fa["recommendation"]["estimated_annual_inr"] == {"p10": 0, "p50": 0, "p90": 0}


def test_hygiene6_ws_session_cleanup_and_malformed_messages():
    """Sessions are removed from SESSIONS on disconnect or after report; malformed WS messages are ignored."""
    client = TestClient(main.app)

    # 1. Malformed messages don't crash WS, and disconnect removes session from SESSIONS
    sid = client.post("/api/sessions", json={"level_id": "level1", "mode": "assisted"}).json()["session_id"]
    assert sid in main.sessions.SESSIONS
    with client.websocket_connect(f"/ws/session/{sid}") as ws:
        assert ws.receive_json()["type"] == "tick"
        ws.send_text("not-valid-json{{{")
        ws.send_json(["a", "list", "not", "dict"])
        ws.send_json({"type": "action"})  # missing device_id and action
        ws.send_json({"type": "action", "device_id": "C1B-LIGHT-1", "action": "bogus_action"})
        ws.send_json({"type": "speed", "seconds_per_step": "not-a-number"})
        # Connection must still be alive and accept a valid action
        ws.send_json({"type": "action", "device_id": "C1B-LIGHT-1", "action": "switch_off"})
        got_outcome = False
        for _ in range(3):
            if ws.receive_json()["type"] == "outcome":
                got_outcome = True
                break
        assert got_outcome
    assert sid not in main.sessions.SESSIONS, "session leaked in SESSIONS after disconnect"

    # 2. Session is also removed from SESSIONS right after report is sent
    sid2 = client.post("/api/sessions", json={"level_id": "level1", "mode": "assisted"}).json()["session_id"]
    sess2 = main.sessions.SESSIONS[sid2]
    # Fast-forward world to the final step so next tick emits report
    while True:
        try:
            sess2.world.step()
        except StopIteration:
            break
    with client.websocket_connect(f"/ws/session/{sid2}") as ws2:
        rep = ws2.receive_json()
        assert rep["type"] == "report"
        assert sid2 not in main.sessions.SESSIONS, "session still in SESSIONS after report"


def test_hygiene7_analytics_unknown_returns_404():
    """/api/analytics/{name} returns 404 for unknown names."""
    client = TestClient(main.app)
    r = client.get("/api/analytics/does_not_exist")
    assert r.status_code == 404


def test_results9_comparison_endpoint_decisions_ghost_and_headless(tmp_path: Path, monkeypatch):
    """/api/results/comparison runs real headless Q-learning, greedy, random rookie (cached) + recorded player run."""
    import json
    from backend.app import results as results_mod
    from backend.tests.test_golden import _match

    results_mod.clear_comparison_cache()
    db_file = _make_seeded_db(tmp_path)
    # Seed one player run for level1 in decisions
    db.insert_decision(
        {
            "session_id": "S-best",
            "player": "Siddharth",
            "mode": "assisted",
            "night_id": "level1",
            "clock": "20:00",
            "zone_id": "C1B",
            "device_id": "C1B-LIGHT-1",
            "action": "switch_off",
            "result": "fixed_right",
            "points": 1.0,
            "kwh_saved": 6.27,
            "l_saved": 0.0,
            "inr_saved": 45.77,
        },
        db_path=db_file,
    )
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    monkeypatch.setattr(main, "DB_PATH", db_file)
    monkeypatch.setattr(main, "OUT", out_dir)
    client = TestClient(main.app)

    r1 = client.get("/api/results/comparison?night_id=level1")
    assert r1.status_code == 200
    body1 = r1.json()
    fx = json.loads((FIXTURES / "results_comparison.json").read_text(encoding="utf-8"))
    assert not _match(fx, body1)

    by_key = {e["key"]: e for e in body1["entries"]}
    assert list(by_key.keys()) == ["nobody", "rookie", "greedy", "assisted", "ai_warden"]
    assert all(e["source"] in {"computed", "recorded"} for e in body1["entries"])
    assert by_key["nobody"]["source"] == "computed"
    assert by_key["rookie"]["source"] == "computed"
    assert by_key["greedy"]["source"] == "computed"
    assert by_key["ai_warden"]["source"] == "computed"
    assert by_key["assisted"]["source"] == "recorded"
    assert by_key["assisted"]["inr_saved"] == pytest.approx(45.77, abs=0.05)
    assert by_key["ai_warden"]["inr_saved"] > 0.0
    assert by_key["ai_warden"]["inr_saved"] >= by_key["rookie"]["inr_saved"]

    # Cached per night_id: second call hits _COMPARISON_CACHE without recomputing
    cache_hits = len(results_mod._COMPARISON_CACHE)
    r1_cached = client.get("/api/results/comparison?night_id=level1")
    assert r1_cached.status_code == 200
    assert r1_cached.json() == body1
    assert len(results_mod._COMPARISON_CACHE) == cache_hits

    # Seed42 runs real headless Q-learning / greedy / random on World (no recorded player run -> omitted, no simulated)
    r2 = client.get("/api/results/comparison?night_id=seed42")
    assert r2.status_code == 200
    by_key2 = {e["key"]: e for e in r2.json()["entries"]}
    assert list(by_key2.keys()) == ["nobody", "rookie", "greedy", "ai_warden"]
    assert all(e["source"] == "computed" for e in by_key2.values())
    assert by_key2["ai_warden"]["inr_saved"] > 500.0
    assert by_key2["ai_warden"]["inr_saved"] > by_key2["rookie"]["inr_saved"]


def test_results10_detection_merges_scorecard_and_model_card(tmp_path: Path, monkeypatch):
    """/api/results/detection merges scorecard + model_card per_zone with fixture fallback."""
    import json
    from backend.tests.test_golden import _match

    fx = json.loads((FIXTURES / "results_detection.json").read_text(encoding="utf-8"))
    out_dir = tmp_path / "out"
    (out_dir / "models").mkdir(parents=True)
    monkeypatch.setattr(main, "OUT", out_dir)
    client = TestClient(main.app)

    # Missing both files -> fixture fallback still matches contract
    r_fb = client.get("/api/results/detection")
    assert r_fb.status_code == 200
    assert not _match(fx, r_fb.json())

    # Real scorecard + real model_card -> merged cleanly
    (out_dir / "scorecard.json").write_text(
        json.dumps(
            {
                "scenarios": [
                    {"scenario": "phantom_load", "precision": 0.99, "recall": 1.0, "median_delay_steps": 1}
                ],
                "false_alarms_per_week": 0.5,
            }
        ),
        encoding="utf-8",
    )
    (out_dir / "models" / "model_card.json").write_text(
        json.dumps(
            {
                "version": "test-gbr-1",
                "baseline": {
                    "model": "HistGradientBoostingRegressor",
                    "per_zone": [
                        {"zone_id": "LAB", "metric": "energy", "cv_rmse": 0.12, "nmbe": -0.01, "r2": 0.95, "passes_g14": True}
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    r_live = client.get("/api/results/detection")
    assert r_live.status_code == 200
    body = r_live.json()
    assert not _match(fx, body)
    assert body["model_version"] == "test-gbr-1"
    assert body["false_alarms_per_week"] == 0.5
    assert body["scenarios"][0]["precision"] == 0.99
    assert body["per_zone"][0]["cv_rmse"] == 0.12


def test_sohan_real_outputs_served_without_fixture_fallback():
    """Verify live endpoints read Sohan's real data_engine/out/* incident outputs, ablation, and top_incidents."""
    import json

    out_dir = main.OUT
    if not (out_dir / "anomalies.json").exists() or not (out_dir / "assumptions.json").exists():
        pytest.skip("data_engine/out/ artifacts not built yet")

    client = TestClient(main.app)

    real_anoms = json.loads((out_dir / "anomalies.json").read_text(encoding="utf-8"))
    got_anoms = client.get("/api/anomalies").json()
    assert len(got_anoms) == len(real_anoms) > 0
    # Verify incident fields are present
    first = got_anoms[0]
    assert {"anomaly_id", "zone_id", "metric", "label", "start", "end", "n_intervals", "excess"} <= set(first.keys())

    # Verify /api/readings joins anomaly_id across ALL intervals of a multi-interval incident
    multi = next((a for a in real_anoms if a.get("n_intervals", 1) >= 3), None)
    assert multi is not None, "expected at least one multi-interval incident in real anomalies.json"
    r_reads = client.get(
        f"/api/readings?zone_id={multi['zone_id']}&metric={multi['metric']}&start={multi['start']}&end={multi['end']}"
    ).json()
    assert len(r_reads) >= 3
    matched_ids = [r["anomaly_id"] for r in r_reads if r["anomaly_id"] == multi["anomaly_id"]]
    assert len(matched_ids) >= 3, f"expected incident anomaly_id joined across intervals, got {r_reads[:5]}"

    real_assump = json.loads((out_dir / "assumptions.json").read_text(encoding="utf-8"))
    got_assump = client.get("/api/assumptions").json()
    assert got_assump == real_assump

    got_recs = client.get("/api/recommendations").json()
    assert len(got_recs) > 0
    assert all(r["estimated_annual"]["kind"] == "estimated" for r in got_recs)

    # /api/analytics/scorecard exposes all 4 ablation variants + Sohan's v1.6 pass-through fields
    got_sc = client.get("/api/analytics/scorecard").json()
    real_sc = json.loads((out_dir / "scorecard.json").read_text(encoding="utf-8"))
    assert got_sc == real_sc
    variants = [v["variant"] for v in got_sc["ablation"]]
    assert variants == ["median_baseline", "gbr_baseline", "gbr_plus_iforest", "gbr_plus_iforest_plus_cusum"]
    assert all("false_alarms" in v and len(v["scenarios"]) >= 4 for v in got_sc["ablation"])
    assert all("iforest_hit_rate" in s for s in got_sc["scenarios"])
    for k in ("confirmed_high", "confirmed_total", "genuine_high", "genuine_total", "drift_trace"):
        assert k in got_sc

    # /api/analytics/montecarlo exposes all 3 policies + top_incidents with P10 <= P50 <= P90
    got_mc = client.get("/api/analytics/montecarlo").json()
    policy_names = [p["policy"] for p in got_mc["policies"]]
    assert policy_names == ["no_action", "threshold_only", "ai_warden_assisted"]
    assert len(got_mc["top_incidents"]) > 0
    for inc in got_mc["top_incidents"]:
        inr = inc["estimated_annual_inr"]
        assert inr["p10"] <= inr["p50"] <= inr["p90"]

    got_summ = client.get("/api/summary").json()
    assert got_summ["kpis"]["open_alerts"] == len(real_anoms)

    if (out_dir / "rl.json").exists() and (out_dir / "ghost_seed42.json").exists():
        real_rl = json.loads((out_dir / "rl.json").read_text(encoding="utf-8"))
        fx_rl = json.loads((FIXTURES / "rl.json").read_text(encoding="utf-8"))
        got_rl = client.get("/api/analytics/rl").json()
        assert got_rl == real_rl
        assert got_rl != fx_rl
        assert all("avg_inr_saved" in b and "avg_points" in b for b in got_rl["baselines"])

        real_ghost = json.loads((out_dir / "ghost_seed42.json").read_text(encoding="utf-8"))
        fx_ghost = json.loads((FIXTURES / "ghost_level5_seed42.json").read_text(encoding="utf-8"))
        got_ghost = client.get("/api/ghost/seed42").json()
        assert got_ghost == real_ghost
        assert got_ghost != fx_ghost

        comp = client.get("/api/results/comparison?night_id=seed42").json()
        ai_entry = next(e for e in comp["entries"] if e["key"] == "ai_warden")
        assert ai_entry["source"] == "computed"
        assert ai_entry["inr_saved"] == pytest.approx(real_ghost["score"]["inr_saved"])


def test_level1_c1b_empty_but_powered_label_and_scoring():
    """Level 1 C1B fault uses empty_but_powered label, has matching recommendation template, and scores properly."""
    night = load_night("level1")
    e1 = next(e for e in night["events"] if e["event_id"] == "E1")
    assert e1["zone_id"] == "C1B"
    assert e1["scenario"] == "empty_but_powered"
    assert ("C1B", "empty_but_powered") in recommend.TEMPLATES

    w = World(night)
    for _ in range(7):  # step 6 = 19:30
        w.step()
    out = w.apply_action("C1B-LIGHT-1", "switch_off")
    assert out["result"] == "fixed_right"
    assert out["points"] == 1.0
    assert "Classroom 1B" in out["recommendation"]["text"]
    rep = w.report()
    assert rep["by_skill"]["phantom"] == 1.0
    assert rep["totals"]["points"] == rep["totals"]["max_points"] == 2.0


def test_rl_and_ghost_prewired_live_and_fixture_fallback(tmp_path: Path, monkeypatch):
    """/api/analytics/rl, /api/ghost/{night_id}, and /api/results/comparison read out/ when present, else fallback."""
    import json

    empty_out = tmp_path / "out"
    empty_out.mkdir()
    monkeypatch.setattr(main, "OUT", empty_out)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "no.db")
    client = TestClient(main.app)

    # 1. Absent from out/ -> fixture fallback on rl & ghost; comparison still computes via real Q-table
    fx_rl = json.loads((FIXTURES / "rl.json").read_text(encoding="utf-8"))
    fx_ghost = json.loads((FIXTURES / "ghost_level5_seed42.json").read_text(encoding="utf-8"))
    assert client.get("/api/analytics/rl").json() == fx_rl
    assert client.get("/api/ghost/seed42").json() == fx_ghost
    comp_cmp = client.get("/api/results/comparison?night_id=seed42").json()
    ai_cmp = next(e for e in comp_cmp["entries"] if e["key"] == "ai_warden")
    assert ai_cmp["source"] == "computed"

    # 2. Present in out/ -> live rl.json (with unknown pass-through keys) and ghost_seed42.json used directly
    live_rl = dict(fx_rl, episodes=99999, custom_passthrough_key={"ok": True})
    live_ghost = dict(fx_ghost, score={"points": 4.5, "inr_saved": 1234.5})
    (empty_out / "rl.json").write_text(json.dumps(live_rl), encoding="utf-8")
    (empty_out / "ghost_seed42.json").write_text(json.dumps(live_ghost), encoding="utf-8")

    got_live_rl = client.get("/api/analytics/rl").json()
    assert got_live_rl["episodes"] == 99999
    assert got_live_rl["custom_passthrough_key"] == {"ok": True}
    assert client.get("/api/ghost/seed42").json()["score"]["points"] == 4.5

    # scorecard.json also passes through arbitrary keys untouched
    fx_sc = json.loads((FIXTURES / "scorecard.json").read_text(encoding="utf-8"))
    live_sc = dict(fx_sc, extra_custom_field=123)
    (empty_out / "scorecard.json").write_text(json.dumps(live_sc), encoding="utf-8")
    assert client.get("/api/analytics/scorecard").json()["extra_custom_field"] == 123


def test_finished_sessions_recorded_and_reset_demo(tmp_path: Path, monkeypatch):
    """Finished rookie/assisted sessions record full plays in decisions; reset_demo clears them back to simulated."""
    import asyncio
    import httpx
    from backend.scripts.reset_demo import reset_demo

    class _NoopStream:
        def update(self, zone_id, metric, value, ctx):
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

    class _FastDet:
        def stream(self):
            return _NoopStream()

    db_file = _make_seeded_db(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    monkeypatch.setattr(db, "DB_PATH", db_file)
    monkeypatch.setattr(main, "DB_PATH", db_file)
    monkeypatch.setattr(main, "OUT", out_dir)
    client = TestClient(main.app)

    # Before any human play -> computed policies only (no simulated stand-in for player)
    comp0 = {e["key"]: e for e in client.get("/api/results/comparison?night_id=level1").json()["entries"]}
    assert comp0["rookie"]["source"] == "computed"
    assert comp0["greedy"]["source"] == "computed"
    assert comp0["ai_warden"]["source"] == "computed"
    assert "assisted" not in comp0

    # 1. Play a full rookie session (misses E1, leaves E2 genuine alone) -> finishes with dawn report
    sr = Session(load_night("level1"), mode="rookie", player="RookieP", detector=_FastDet())
    rep_r = None
    for _ in range(55):
        msgs = sr.tick()
        for m in msgs:
            if m["type"] == "report":
                rep_r = m
        if rep_r:
            break
    assert rep_r is not None and rep_r["night_id"] == "level1"

    # 2. Play a full assisted session (fixes E1, leaves E2 genuine alone) -> finishes with dawn report
    sa = Session(load_night("level1"), mode="assisted", player="AssistedP", detector=_FastDet())
    acted = False
    rep_a = None
    for _ in range(55):
        msgs = sa.tick()
        if not acted and msgs[0]["type"] == "tick" and msgs[0]["clock"] == "20:00":
            sa.act("C1B-LIGHT-1", "switch_off")
            acted = True
        for m in msgs:
            if m["type"] == "report":
                rep_a = m
        if rep_a:
            break
    assert rep_a is not None and rep_a["night_id"] == "level1"

    # Recorded player run now appears with source="recorded", alongside computed policies!
    comp1 = {e["key"]: e for e in client.get("/api/results/comparison?night_id=level1").json()["entries"]}
    assert comp1["rookie"]["source"] == "computed"
    assert comp1["greedy"]["source"] == "computed"
    assert comp1["ai_warden"]["source"] == "computed"
    assert comp1["assisted"]["source"] == "recorded"
    assert comp1["assisted"]["points"] == 2.0  # E1 fixed (1.0) + E2 genuine untouched (1.0)
    assert comp1["assisted"]["inr_saved"] > 40.0

    # Leaderboard also has both recorded players
    lb = client.get("/api/leaderboard?night_id=level1").json()
    assert len(lb) == 2

    # POST /api/admin/reset rejects non-127.0.0.1 requests with 403 (including default TestClient host "testclient")
    assert client.post("/api/admin/reset").status_code == 403

    # POST /api/admin/reset accepts 127.0.0.1 and clears BOTH in-memory SESSIONS and decisions
    main.sessions.SESSIONS["S-temp"] = sa

    async def _post_local_reset():
        transport_local = httpx.ASGITransport(app=main.app, client=("127.0.0.1", 54321))
        async with httpx.AsyncClient(transport=transport_local, base_url="http://127.0.0.1") as ac:
            return await ac.post("/api/admin/reset")

    r_reset = asyncio.run(_post_local_reset())
    assert r_reset.status_code == 200
    stats = r_reset.json()
    assert stats["ok"] is True
    assert stats["sessions_cleared"] >= 1
    assert stats["decisions_deleted"] >= 4
    assert main.sessions.SESSIONS == {}
    assert client.get("/api/leaderboard?night_id=level1").json() == []
    comp2 = {e["key"]: e for e in client.get("/api/results/comparison?night_id=level1").json()["entries"]}
    assert comp2["rookie"]["source"] == "computed"
    assert "assisted" not in comp2

    # reset_demo() falls back to DB-only when server is unreachable
    db.insert_decision(
        {
            "session_id": "S-offline",
            "player": "OfflineP",
            "mode": "assisted",
            "night_id": "level1",
            "clock": "20:00",
            "zone_id": "C1B",
            "device_id": "C1B-LIGHT-1",
            "action": "switch_off",
            "result": "fixed_right",
            "points": 1.0,
            "kwh_saved": 6.0,
            "l_saved": 0.0,
            "inr_saved": 43.8,
        },
        db_path=db_file,
    )
    fb = reset_demo(db_path=db_file, server_url="http://127.0.0.1:1/api/admin/reset", timeout=0.5)
    assert fb["mode"] == "db_only"
    assert fb["decisions_deleted"] == 1
    assert client.get("/api/leaderboard?night_id=level1").json() == []


def test_forecast_endpoint_live_filters_and_fixture_fallback(tmp_path: Path, monkeypatch):
    """GET /api/forecast serves data_engine/out/forecast.json with zone_id/metric filters and fixture fallback."""
    import json

    client = TestClient(main.app)

    # 1. Live file check (when data_engine/out/forecast.json is built)
    live_path = main.OUT / "forecast.json"
    if live_path.exists():
        real_doc = json.loads(live_path.read_text(encoding="utf-8"))
        fx_doc = json.loads((FIXTURES / "forecast.json").read_text(encoding="utf-8"))
        got_all = client.get("/api/forecast").json()
        assert got_all == real_doc
        assert got_all != fx_doc
        assert got_all["horizon_hours"] == 24
        assert len(got_all["zones"]) == 10
        assert all(len(z["points"]) == 96 for z in got_all["zones"])

        # Filter by zone_id
        got_wash = client.get("/api/forecast?zone_id=WASH").json()
        assert {z["zone_id"] for z in got_wash["zones"]} == {"WASH"}
        assert {z["metric"] for z in got_wash["zones"]} == {"energy", "water"}

        # Filter by metric
        got_water = client.get("/api/forecast?metric=water").json()
        assert len(got_water["zones"]) == 3
        assert all(z["metric"] == "water" and z["unit"] == "L" for z in got_water["zones"])

        # Filter by both zone_id and metric
        got_lab_e = client.get("/api/forecast?zone_id=LAB&metric=energy").json()
        assert len(got_lab_e["zones"]) == 1
        assert got_lab_e["zones"][0]["zone_id"] == "LAB"
        assert got_lab_e["zones"][0]["metric"] == "energy"
        assert got_lab_e["zones"][0]["unit"] == "kWh"
        assert len(got_lab_e["zones"][0]["points"]) == 96

        # Empty filter match returns empty zones list (no fixture fallback)
        got_none = client.get("/api/forecast?zone_id=LAB&metric=water").json()
        assert got_none["zones"] == []
        assert got_none["as_of"] == real_doc["as_of"]

    # 2. Missing forecast.json -> falls back to contracts/fixtures/forecast.json (and still filters)
    empty_out = tmp_path / "out"
    empty_out.mkdir()
    monkeypatch.setattr(main, "OUT", empty_out)
    fx_doc = json.loads((FIXTURES / "forecast.json").read_text(encoding="utf-8"))
    got_fb = client.get("/api/forecast").json()
    assert got_fb == fx_doc
    got_fb_lab = client.get("/api/forecast?zone_id=LAB&metric=energy").json()
    assert len(got_fb_lab["zones"]) == 1
    assert got_fb_lab["zones"][0]["zone_id"] == "LAB"
    got_fb_empty = client.get("/api/forecast?zone_id=NOPE").json()
    assert got_fb_empty["zones"] == []















