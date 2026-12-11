"""Backend smoke test: hits every HTTP endpoint via TestClient and plays Level 1 headless.

Usage (from repo root):
    .venv\\Scripts\\python backend/scripts/smoke.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.app.game.world import load_night  # noqa: E402
from backend.app.main import app, sessions  # noqa: E402
from backend.app.session import Session  # noqa: E402


GET_ENDPOINTS: list[tuple[str, int]] = [
    ("/api/health", 200),
    ("/api/zones", 200),
    ("/api/levels", 200),
    ("/api/readings?zone_id=LAB&metric=energy", 200),
    ("/api/anomalies", 200),
    ("/api/recommendations", 200),
    ("/api/assumptions", 200),
    ("/api/summary", 200),
    ("/api/analytics/scorecard", 200),
    ("/api/analytics/montecarlo", 200),
    ("/api/analytics/rl", 200),
    ("/api/analytics/unknown", 404),
    ("/api/model-card", 200),
    ("/api/ghost/seed42", 200),
    ("/api/leaderboard", 200),
    ("/api/results/comparison?night_id=level1", 200),
    ("/api/results/detection", 200),
    ("/api/forecast", 200),
    ("/api/forecast?zone_id=LAB&metric=energy", 200),
]


def _run_level1_headless() -> tuple[bool, float, str]:
    t0 = time.perf_counter()
    night = load_night("level1")
    s = Session(night, mode="assisted", player="SmokeTest")
    fault = next(e for e in night["events"] if e["scenario"] != "genuine")

    ticks = 0
    alerts = 0
    acted = False
    report = None

    for _ in range(60):
        msgs = s.tick()
        for m in msgs:
            mtype = m["type"]
            if mtype == "tick":
                ticks += 1
                if not acted and m["clock"] == "20:00":
                    out = s.act(fault["device_ids"][0], fault["best_action"])
                    assert out["result"] == "fixed_right", f"unexpected outcome: {out}"
                    acted = True
            elif mtype == "alert":
                alerts += 1
            elif mtype == "report":
                report = m
        if report is not None:
            break

    ms = (time.perf_counter() - t0) * 1000.0
    ok = (
        ticks == 49
        and acted
        and report is not None
        and report["totals"]["points"] == report["totals"]["max_points"]
    )
    detail = (
        f"ticks={ticks}, alerts={alerts}, "
        f"pts={report['totals']['points']}/{report['totals']['max_points']}"
        if report
        else f"ticks={ticks}, no report"
    )
    return ok, ms, detail


def _run_ws_roundtrip(client: TestClient) -> tuple[bool, float, str]:
    t0 = time.perf_counter()
    r = client.post("/api/sessions", json={"level_id": "level1", "mode": "assisted", "player": "SmokeWS"})
    if r.status_code != 200:
        return False, (time.perf_counter() - t0) * 1000.0, f"POST /api/sessions -> {r.status_code}"
    sid = r.json()["session_id"]
    got_tick = False
    got_outcome = False
    got_feed = False
    got_zupd = False
    with client.websocket_connect("/ws/console") as cws:
        with client.websocket_connect(f"/ws/session/{sid}") as sws:
            got_tick = sws.receive_json().get("type") == "tick"
            sws.send_json({"type": "action", "device_id": "C1B-LIGHT-1", "action": "switch_off"})
            for _ in range(3):
                if sws.receive_json().get("type") == "outcome":
                    got_outcome = True
                    break
            got_feed = cws.receive_json().get("type") == "feed"
            got_zupd = cws.receive_json().get("type") == "zone_update"
    cleaned = sid not in sessions.SESSIONS
    ms = (time.perf_counter() - t0) * 1000.0
    ok = got_tick and got_outcome and got_feed and got_zupd and cleaned
    detail = f"tick={got_tick} outcome={got_outcome} feed={got_feed} zone_update={got_zupd} cleaned={cleaned}"
    return ok, ms, detail


def main() -> int:
    client = TestClient(app)
    rows: list[tuple[str, bool, float, str]] = []

    for path, expected_status in GET_ENDPOINTS:
        t0 = time.perf_counter()
        try:
            r = client.get(path)
            ms = (time.perf_counter() - t0) * 1000.0
            ok = r.status_code == expected_status
            detail = f"HTTP {r.status_code}"
            if ok and expected_status == 200:
                body = r.json()
                size = len(body) if isinstance(body, (list, dict)) else 1
                detail += f" ({type(body).__name__}, {size})"
        except Exception as exc:  # pragma: no cover
            ms = (time.perf_counter() - t0) * 1000.0
            ok = False
            detail = f"ERROR: {exc}"
        rows.append((f"GET {path}", ok, ms, detail))

    ok_ws, ms_ws, det_ws = _run_ws_roundtrip(client)
    rows.append(("POST+WS /api/sessions + /ws/*", ok_ws, ms_ws, det_ws))

    ok_l1, ms_l1, det_l1 = _run_level1_headless()
    rows.append(("HEADLESS Level 1 full night", ok_l1, ms_l1, det_l1))

    # Print formatted table
    print(f"{'CHECK':<46} {'STATUS':<6} {'TIME (ms)':>10}  DETAIL")
    print("-" * 100)
    passed = 0
    for name, ok, ms, detail in rows:
        status = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        print(f"{name:<46} {status:<6} {ms:>10.1f}  {detail}")
    print("-" * 100)
    print(f"Summary: {passed}/{len(rows)} passed")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
