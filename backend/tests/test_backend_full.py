"""Comprehensive backend tests for ECOHAUNT (World, Levels, Session, DB, Recommendations, APIs)."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import db, main, recommend, savings
from backend.app.config import FIXTURES, ROOT
from backend.app.game.world import World, list_levels, load_night, random_night
from backend.app.session import Session
from backend.tests.test_golden import _match


def _seed_temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "greencampus.db"
    schema = (ROOT / "contracts" / "schema.sql").read_text(encoding="utf-8")
    con = sqlite3.connect(db_file)
    con.executescript(schema)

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
                (
                    d["device_id"],
                    z["zone_id"],
                    d["kind"],
                    d["label"],
                    d["rated_kw"],
                    d["rated_lpm"],
                    1 if d["always_on"] else 0,
                ),
            )

    con.executemany(
        "INSERT INTO readings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("2026-11-03T02:00", "LAB", "energy", 1.05, "kWh", 0, 0, 0, "weekday", 2, 20.5),
            ("2026-11-03T02:15", "LAB", "energy", 1.12, "kWh", 0, 0, 0, "weekday", 2, 20.4),
            ("2026-11-03T02:15", "WASH", "water", 115.0, "L", 0, 0, 0, "weekday", 2, 20.4),
            ("2026-11-03T02:15", "C1B", "energy", 0.02, "kWh", 0, 0, 0, "weekday", 2, 20.4),
        ],
    )
    con.commit()
    con.close()

    db.upsert_anomalies(
        [
            {
                "anomaly_id": "A0001",
                "ts": "2026-11-03T02:00",
                "zone_id": "LAB",
                "metric": "energy",
                "actual": 1.05,
                "expected": 0.06,
                "robust_z": 11.2,
                "iforest": True,
                "confidence": "high",
                "label": "phantom_load",
                "explanation": "Computer lab drew 1.05 kWh at 02:00 with nobody inside.",
                "acknowledged": False,
            },
            {
                "anomaly_id": "A0002",
                "ts": "2026-11-03T02:15",
                "zone_id": "WASH",
                "metric": "water",
                "actual": 115.0,
                "expected": 12.0,
                "robust_z": 7.8,
                "iforest": False,
                "confidence": "review",
                "label": "night_leak",
                "explanation": "",
                "acknowledged": False,
            },
        ],
        db_path=db_file,
    )
    db.insert_decision(
        {
            "session_id": "S-test",
            "player": "Siddharth",
            "mode": "assisted",
            "night_id": "level1",
            "clock": "20:00",
            "zone_id": "C1B",
            "device_id": "C1B-LIGHT-1",
            "action": "switch_off",
            "result": "fixed_right",
            "points": 1.0,
            "kwh_saved": 6.6,
            "l_saved": 0.0,
            "inr_saved": 48.18,
        },
        db_path=db_file,
    )
    return db_file


def test_world_deterministic_and_full_night():
    night = load_night("level1")
    w1, w2 = World(night), World(night)
    ticks1 = []
    ticks2 = []
    while True:
        try:
            ticks1.append(w1.step())
            ticks2.append(w2.step())
        except StopIteration:
            break
    assert len(ticks1) == 49
    assert ticks1[0]["clock"] == "18:00"
    assert ticks1[-1]["clock"] == "06:00"
    assert ticks1 == ticks2


def test_world_perfect_play_and_maintenance_delay():
    # Level 1 perfect play
    w = World(load_night("level1"))
    for _ in range(7):  # up to 19:30 (step 6)
        w.step()
    out = w.apply_action("C1B-LIGHT-1", "switch_off")
    assert out["result"] == "fixed_right"
    assert out["kwh_saved"] > 0
    assert out["inr_effect"] > 0
    # Acting on second device in same event should not penalize or double-count
    out2 = w.apply_action("C1B-FAN-1", "switch_off")
    assert out2["result"] == "fixed_right"
    assert out2["kwh_saved"] == 0.0
    rep = w.report()
    assert rep["totals"]["points"] == rep["totals"]["max_points"] == 2.0

    # Level 3 maintenance stops leak after 1 step
    w3 = World(load_night("level3"))
    for _ in range(25):  # reach 00:00 (step 24)
        t = w3.step()
    assert t["clock"] == "00:00"
    wash_before = next(z for z in t["zones"] if z["zone_id"] == "WASH")
    assert wash_before["water_l"] > 50
    o3 = w3.apply_action("WASH-CISTERN-1", "report_maintenance")
    assert o3["result"] == "fixed_right"
    assert o3["l_saved"] > 0
    # Step 25 (00:15): 1 full step of maintenance delay, leak still active
    t_delay = w3.step()
    wash_delay = next(z for z in t_delay["zones"] if z["zone_id"] == "WASH")
    assert wash_delay["water_l"] > 50
    # Step 26 (00:30): maintenance has now taken effect
    t_after = w3.step()
    wash_after = next(z for z in t_after["zones"] if z["zone_id"] == "WASH")
    assert wash_after["water_l"] == 0.0


def test_all_five_levels_and_random_night():
    lvls = list_levels()
    assert [l["level_id"] for l in lvls] == ["level1", "level2", "level3", "level4", "level5"]

    n1 = random_night(42)
    n2 = random_night(42)
    assert n1 == n2
    assert n1["night_id"] == "seed42"
    faults = [e for e in n1["events"] if e["scenario"] != "genuine"]
    traps = [e for e in n1["events"] if e["scenario"] == "genuine"]
    assert 2 <= len(faults) <= 4
    assert 1 <= len(traps) <= 2


def test_session_ghost_mode_and_performance():
    night = random_night(42)
    s = Session(night, mode="ghost", player="Siddharth")
    t0 = time.perf_counter()
    msgs = s.tick()
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 2000, f"tick took {elapsed_ms:.1f} ms (must be well inside 6000 ms tick)"
    tick = msgs[0]
    assert tick["type"] == "tick"
    assert tick["ghost"] is not None
    assert {"zone_id", "x", "y"} <= set(tick["ghost"].keys())
    rep = s.build_report()
    assert rep["ghost"] is not None
    assert not _match(json.loads((FIXTURES / "ws_report.json").read_text()), rep)


def test_live_db_endpoints_match_golden_fixtures(tmp_path, monkeypatch):
    db_file = _seed_temp_db(tmp_path)
    monkeypatch.setattr(main, "DB_PATH", db_file)

    client = TestClient(main.app)
    checks = {
        "/api/zones": "zones.json",
        "/api/readings?zone_id=LAB&metric=energy": "readings_lab_energy.json",
        "/api/anomalies": "anomalies.json",
        "/api/recommendations": "recommendations.json",
        "/api/assumptions": "assumptions.json",
        "/api/summary": "summary.json",
        "/api/leaderboard": "leaderboard.json",
        "/api/join": "join.json",
    }
    for path, fx_name in checks.items():
        r = client.get(path)
        assert r.status_code == 200, path
        fx = json.loads((FIXTURES / fx_name).read_text(encoding="utf-8"))
        errs = _match(fx, r.json())
        assert not errs, f"{path}: {errs}"

    # Verify POST /api/sessions with seed works
    r_sess = client.post("/api/sessions", json={"seed": 42, "mode": "ghost", "player": "Siddharth"})
    assert r_sess.status_code == 200
    body = r_sess.json()
    assert body["night"]["night_id"] == "seed42"
    assert not _match(json.loads((FIXTURES / "session_created.json").read_text()), body)


def test_savings_and_recommend_unit():
    a = savings.assumptions()
    assert any(item["key"] == "tariff" for item in a)
    est = savings.estimate_annual_savings(10.0, 0.0, label="phantom_load", seed=1)
    assert est["inr"]["p10"] <= est["inr"]["p50"] <= est["inr"]["p90"]
    assert est["kind"] == "estimated"
    exp = recommend.explanation_for("LAB", "energy", 4.1, 0.3, "phantom_load", "20:15")
    assert "Computer lab" in exp and "4.10 kWh" in exp
