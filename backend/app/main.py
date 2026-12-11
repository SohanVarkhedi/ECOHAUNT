"""FastAPI app: API + WebSockets + static frontend. Owner: Siddharth. Contract: contracts/CONTRACTS.md."""
import asyncio
import json

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from . import session as sessions
from .config import FRONTEND, OUT, SECONDS_PER_STEP, VERSION
from .fixtures import fixture, real_or_fixture

app = FastAPI(title="GreenCampus Night Warden")
console_clients: set[WebSocket] = set()


def _out(name):
    p = OUT / name
    if not p.exists():
        raise FileNotFoundError(p)
    return json.loads(p.read_text())


def _not_ready(*a, **k):
    raise NotImplementedError


@app.get("/api/health")
def health():
    return {"ok": True, "version": VERSION}


@app.get("/api/zones")
def zones():
    return real_or_fixture(_not_ready, "zones.json")


@app.get("/api/levels")
def levels():
    from .game.world import list_levels
    return real_or_fixture(list_levels, "levels.json") or fixture("levels.json")


@app.get("/api/readings")
def readings(zone_id: str = "LAB", metric: str = "energy", start: str | None = None, end: str | None = None):
    return real_or_fixture(_not_ready, "readings_lab_energy.json")


@app.get("/api/anomalies")
def anomalies(zone_id: str | None = None, since: str | None = None):
    return real_or_fixture(_not_ready, "anomalies.json")


@app.get("/api/recommendations")
def recs():
    from .recommend import recommendations
    return real_or_fixture(recommendations, "recommendations.json", None)


@app.get("/api/assumptions")
def assumptions():
    from .savings import assumptions as a
    return real_or_fixture(a, "assumptions.json")


@app.get("/api/summary")
def summary():
    return real_or_fixture(_not_ready, "summary.json")


@app.get("/api/analytics/{name}")
def analytics(name: str):
    if name not in {"scorecard", "montecarlo", "rl"}:
        return {"error": "unknown"}
    return real_or_fixture(_out, f"{name}.json", f"{name}.json")


@app.get("/api/model-card")
def model_card():
    return real_or_fixture(_out, "model_card.json", "models/model_card.json")


@app.get("/api/ghost/{night_id}")
def ghost(night_id: str):
    return real_or_fixture(_out, "ghost_level5_seed42.json", f"ghost_{night_id}.json")


@app.get("/api/join")
def join():
    return real_or_fixture(_not_ready, "join.json")


@app.get("/api/leaderboard")
def leaderboard(night_id: str | None = None):
    return real_or_fixture(_not_ready, "leaderboard.json")


@app.post("/api/sessions")
def create_session(body: dict):
    from .game.world import load_night
    night = real_or_fixture(load_night, "night_level1.json", body.get("level_id", "level1"))
    s = sessions.create(night, body.get("mode", "assisted"), body.get("player", "Warden"))
    return {"session_id": s.id, "night": night}


async def broadcast(msg: dict):
    dead = []
    for ws in console_clients:
        try:
            await ws.send_json(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        console_clients.discard(ws)


@app.websocket("/ws/session/{session_id}")
async def ws_session(ws: WebSocket, session_id: str):
    await ws.accept()
    s = sessions.SESSIONS.get(session_id)
    if not s:
        await ws.close(code=4404); return
    speed = {"v": SECONDS_PER_STEP}

    async def pump():
        while True:
            if not s.paused:
                for m in s.tick():
                    await ws.send_json(m)
                    if m["type"] == "report":
                        return
            await asyncio.sleep(speed["v"])

    task = asyncio.create_task(pump())
    try:
        while True:
            msg = await ws.receive_json()
            t = msg.get("type")
            if t == "action":
                o = s.act(msg["device_id"], msg["action"])
                await ws.send_json(o)
                await broadcast({"type": "feed", "clock": o["clock"], "zone_id": o["zone_id"],
                                 "text": f"{s.player}: {msg['action'].replace('_', ' ')} on {msg['device_id']}",
                                 "delta_kw": 0, "session_id": s.id})
            elif t == "speed":
                speed["v"] = float(msg.get("seconds_per_step", SECONDS_PER_STEP))
            elif t == "pause":
                s.paused = True
            elif t == "resume":
                s.paused = False
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()


@app.websocket("/ws/console")
async def ws_console(ws: WebSocket):
    await ws.accept()
    console_clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        console_clients.discard(ws)


# Fixtures for frontend mock mode, then the static frontend last so /api and /ws win.
from .config import FIXTURES
app.mount("/fixtures", StaticFiles(directory=FIXTURES), name="fixtures")
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
