"""Golden test: every live response must match the fixture Aditya built against.

Rule: every key in the fixture exists in the response (recursively, first list item), with the same
JSON type. A fixture value of null accepts anything; a response value of null is allowed only where
the fixture is null. Extra keys in the response are fine.
"""
import json

from fastapi.testclient import TestClient

from backend.app.config import FIXTURES
from backend.app.main import app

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
