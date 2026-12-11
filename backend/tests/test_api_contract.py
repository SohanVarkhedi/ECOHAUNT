from fastapi.testclient import TestClient
from backend.app.main import app

c = TestClient(app)


def test_health():
    assert c.get("/api/health").json()["ok"]


def test_every_get_endpoint_returns_json():
    for path in ["/api/zones", "/api/levels", "/api/readings", "/api/anomalies", "/api/recommendations",
                 "/api/assumptions", "/api/summary", "/api/analytics/montecarlo", "/api/analytics/rl",
                 "/api/analytics/scorecard", "/api/ghost/seed42", "/api/leaderboard"]:
        r = c.get(path)
        assert r.status_code == 200, path


def test_session_ws_sends_tick_and_accepts_action():
    sid = c.post("/api/sessions", json={"level_id": "level1", "mode": "assisted"}).json()["session_id"]
    with c.websocket_connect(f"/ws/session/{sid}") as ws:
        assert ws.receive_json()["type"] == "tick"
        ws.send_json({"type": "action", "device_id": "C1B-LIGHT-1", "action": "switch_off"})
        msgs = [ws.receive_json() for _ in range(2)]
        assert any(m["type"] == "outcome" for m in msgs)
