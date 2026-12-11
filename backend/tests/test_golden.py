"""Golden test: every live response must match the fixture Aditya built against.

Rule: every key in the fixture exists in the response (recursively, first list item), with the same
JSON type. A fixture value of null accepts anything; a response value of null is allowed only where
the fixture is null. Extra keys in the response are fine.
"""
import json

from fastapi.testclient import TestClient

from backend.app.config import FIXTURES
from backend.app.main import app, sessions
from backend.app.game.world import load_night
from backend.app.session import Session

c = TestClient(app)


def _type(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    return type(v).__name__


def _match(fx, got, path="$"):
    errs = []
    if fx is None:
        return errs
    if _type(fx) != _type(got):
        return [f"{path}: expected {_type(fx)}, got {_type(got)}"]
    if isinstance(fx, dict):
        for k, v in fx.items():
            if k not in got:
                errs.append(f"{path}.{k}: missing")
            else:
                errs += _match(v, got[k], f"{path}.{k}")
    elif isinstance(fx, list) and fx and got:
        sample = fx[0]
        if isinstance(sample, dict):
            # A field that is null in any fixture list element is nullable across items (e.g. zones[].alert_id).
            merged = dict(sample)
            for item in fx[1:]:
                if isinstance(item, dict):
                    for k, v in item.items():
                        if v is None and k in merged:
                            merged[k] = None
            sample = merged
        errs += _match(sample, got[0], f"{path}[0]")
    return errs


ENDPOINTS = {
    "/api/zones": "zones.json", "/api/levels": "levels.json", "/api/readings?zone_id=LAB&metric=energy": "readings_lab_energy.json",
    "/api/anomalies": "anomalies.json", "/api/recommendations": "recommendations.json", "/api/assumptions": "assumptions.json",
    "/api/summary": "summary.json", "/api/analytics/scorecard": "scorecard.json", "/api/analytics/montecarlo": "montecarlo.json",
    "/api/analytics/rl": "rl.json", "/api/ghost/seed42": "ghost_level5_seed42.json", "/api/leaderboard": "leaderboard.json",
    "/api/join": "join.json", "/api/model-card": "model_card.json",
    "/api/results/comparison?night_id=level1": "results_comparison.json",
    "/api/results/detection": "results_detection.json",
    "/api/forecast": "forecast.json",
}


def test_http_matches_fixtures():
    errs = []
    for path, fx in ENDPOINTS.items():
        errs += [f"{path} {e}" for e in _match(json.loads((FIXTURES / fx).read_text()), c.get(path).json())]
    assert not errs, "\n".join(errs)


def test_ws_messages_match_fixtures():
    sid = c.post("/api/sessions", json={"level_id": "level1", "mode": "assisted"}).json()["session_id"]
    with c.websocket_connect(f"/ws/session/{sid}") as ws:
        tick = ws.receive_json()
        assert not _match(json.loads((FIXTURES / "ws_tick.json").read_text()), tick)
        ws.send_json({"type": "action", "device_id": "C1B-LIGHT-1", "action": "switch_off"})
        for _ in range(3):
            m = ws.receive_json()
            if m["type"] == "outcome":
                assert not _match(json.loads((FIXTURES / "ws_outcome.json").read_text()), m)
                return
    raise AssertionError("no outcome message")


def test_post_sessions_matches_fixture():
    fx = json.loads((FIXTURES / "session_created.json").read_text())
    r1 = c.post("/api/sessions", json={"level_id": "level1", "mode": "assisted", "player": "Warden"})
    assert r1.status_code == 200
    assert not _match(fx, r1.json())
    sessions.SESSIONS.pop(r1.json()["session_id"], None)

    r2 = c.post("/api/sessions", json={"seed": 42, "mode": "ghost", "player": "Warden"})
    assert r2.status_code == 200
    assert not _match(fx, r2.json())
    sessions.SESSIONS.pop(r2.json()["session_id"], None)


def test_ws_console_feed_and_zone_update_match_fixtures():
    fx_feed = json.loads((FIXTURES / "ws_feed.json").read_text())
    fx_zupd = json.loads((FIXTURES / "ws_zone_update.json").read_text())

    sid = c.post("/api/sessions", json={"level_id": "level1", "mode": "assisted", "player": "Warden"}).json()["session_id"]
    with c.websocket_connect("/ws/console") as cws:
        with c.websocket_connect(f"/ws/session/{sid}") as sws:
            sws.receive_json()
            sws.send_json({"type": "action", "device_id": "C1B-LIGHT-1", "action": "switch_off"})
            for _ in range(3):
                if sws.receive_json()["type"] == "outcome":
                    break
            feed = cws.receive_json()
            zupd = cws.receive_json()

    assert not _match(fx_feed, feed)
    assert not _match(fx_zupd, zupd)


def test_ws_alert_and_report_match_fixtures():
    fx_alert = json.loads((FIXTURES / "ws_alert.json").read_text())
    fx_report = json.loads((FIXTURES / "ws_report.json").read_text())

    class _AlertStream:
        def __init__(self):
            self.fired = False

        def update(self, zone_id, metric, value, ctx):
            if zone_id == "C1B" and metric == "energy" and not self.fired:
                self.fired = True
                return {
                    "expected": 0.02,
                    "residual": value - 0.02,
                    "robust_z": 9.4,
                    "iforest": True,
                    "flag": True,
                    "new_alert": True,
                    "confidence": "high",
                    "label": "phantom_load",
                }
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

    class _AlertDet:
        def stream(self):
            return _AlertStream()

    # Check ws_alert via live Session
    s = Session(load_night("level1"), mode="assisted", player="Warden", detector=_AlertDet())
    msgs = s.tick()
    alerts = [m for m in msgs if m["type"] == "alert"]
    assert alerts, "expected an alert message"
    assert not _match(fx_alert, alerts[0])

    # Check ws_report over live WebSocket
    sid = c.post("/api/sessions", json={"level_id": "level1", "mode": "assisted", "player": "Warden"}).json()["session_id"]
    sess = sessions.SESSIONS[sid]
    while True:
        try:
            sess.world.step()
        except StopIteration:
            break
    with c.websocket_connect(f"/ws/session/{sid}") as ws:
        rep = ws.receive_json()
    assert rep["type"] == "report"
    assert not _match(fx_report, rep)
