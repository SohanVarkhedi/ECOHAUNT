"""FastAPI app: API + WebSockets + static frontend. Owner: Siddharth. Contract: contracts/CONTRACTS.md."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import io
import json
import os
import socket
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from data_engine.models.detector import Detector

from . import db, recommend, results, savings
from . import session as sessions
from .config import DB_PATH, FIXTURES, FRONTEND, OUT, SECONDS_PER_STEP, VERSION
from .fixtures import fixture, real_or_fixture
from .game.rules import ACTIONS
from .game.world import list_levels, load_night, random_night

app = FastAPI(title="ECOHAUNT")
console_clients: set[WebSocket] = set()
_DETECTOR: Detector | None = None


def _detector() -> Detector:
    global _DETECTOR
    if _DETECTOR is None:
        _DETECTOR = Detector.load()
    return _DETECTOR


def _out(name: str):
    p = OUT / name
    if not p.exists():
        raise FileNotFoundError(p)
    return json.loads(p.read_text(encoding="utf-8"))


def _local_ip() -> str:
    """Detect the laptop's LAN/hotspot IP without making any external network request."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            if ip:
                return ip
    except OSError:
        pass
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


def _match_interval_anomaly(ts: str, intervals: list[tuple[str, str, str]]) -> str | None:
    for start, end, aid in intervals:
        if start <= ts <= end:
            return aid
        if start > ts:
            break
    return None


def _real_readings(zone_id: str, metric: str, start: str | None, end: str | None) -> list[dict[str, Any]]:
    df = db.get_readings_df(zone_id, metric, start=start, end=end, db_path=DB_PATH)
    if df.empty:
        return []
    scored = _detector().score_frame(df)
    intervals = db.load_anomaly_intervals(zone_id, metric, db_path=DB_PATH, out_dir=OUT)
    return [
        {
            "ts": str(r.ts),
            "value": round(float(r.value), 4),
            "expected": round(float(r.expected), 4),
            "occupancy": int(r.occupancy),
            "scheduled": bool(r.scheduled),
            "anomaly_id": _match_interval_anomaly(str(r.ts), intervals),
        }
        for r in scored.itertuples(index=False)
    ]


def _real_anomalies(zone_id: str | None, since: str | None) -> list[dict[str, Any]]:
    rows = db.load_anomalies(zone_id=zone_id, since=since, db_path=DB_PATH, out_dir=OUT)
    for r in rows:
        if not r.get("explanation"):
            r["explanation"] = recommend.explanation_for(
                r["zone_id"], r["metric"], r["actual_total"], r["expected_total"], r["label"], r["start"]
            )
    return rows


def _real_summary() -> dict[str, Any]:
    as_of, df = db.get_latest_day_readings(db_path=DB_PATH)
    anoms = db.load_anomalies(db_path=DB_PATH, out_dir=OUT)
    open_anoms = [a for a in anoms if not a.get("acknowledged")]
    metered_zones = [z for z in db.get_zones(db_path=DB_PATH) if z.get("metrics")]
    if df.empty:
        return {
            "as_of": as_of,
            "kpis": {
                "inr_wasted_today": 0.0,
                "kwh_today": 0.0,
                "l_today": 0.0,
                "open_alerts": len(open_anoms),
                "inr_saved_by_wardens": round(db.get_warden_savings_total(db_path=DB_PATH), 2),
            },
            "zones": [
                {"zone_id": z["zone_id"], "status": "normal", "ratio": 1.0}
                for z in metered_zones
            ],
            "priority": [],
        }
    scored = _detector().score_frame(df)
    open_by_zone: dict[str, list[dict[str, Any]]] = {}
    for a in open_anoms:
        open_by_zone.setdefault(a["zone_id"], []).append(a)

    # Last-24h window relative to as_of for true daily rate (inr_per_day)
    try:
        as_of_dt = datetime.fromisoformat(as_of)
        cutoff_24h = (as_of_dt - timedelta(hours=24)).isoformat(timespec="minutes")
    except ValueError:
        cutoff_24h = as_of[:10]

    energy_df = scored[scored["metric"] == "energy"]
    water_df = scored[scored["metric"] == "water"]

    kwh_today = float(energy_df["value"].sum()) if not energy_df.empty else 0.0
    l_today = float(water_df["value"].sum()) if not water_df.empty else 0.0

    kwh_excess = float((energy_df["value"] - energy_df["expected"]).clip(lower=0.0).sum()) if not energy_df.empty else 0.0
    l_excess = float((water_df["value"] - water_df["expected"]).clip(lower=0.0).sum()) if not water_df.empty else 0.0
    inr_wasted_today = savings.measured_inr(kwh_excess, l_excess)
    inr_saved_by_wardens = db.get_warden_savings_total(db_path=DB_PATH)

    zones_summary: list[dict[str, Any]] = []
    priority_rows: list[dict[str, Any]] = []

    for z in metered_zones:
        zid = z["zone_id"]
        z_df = scored[scored["zone_id"] == zid]
        ratio = 1.0
        if not z_df.empty:
            metric_ratios: list[float] = []
            for _, m_df in z_df.groupby("metric"):
                latest_m = m_df.sort_values("ts").iloc[-1]
                exp = float(latest_m["expected"])
                val = float(latest_m["value"])
                if exp > 1e-6:
                    metric_ratios.append(round(val / exp, 2))
                elif val > 1e-6:
                    metric_ratios.append(round(val, 2))
                else:
                    metric_ratios.append(1.0)
            ratio = max(metric_ratios) if metric_ratios else 1.0
        has_alert = zid in open_by_zone
        zones_summary.append(
            {
                "zone_id": zid,
                "status": "alert" if has_alert else "normal",
                "ratio": ratio,
            }
        )
        if has_alert:
            z_anoms = open_by_zone[zid]
            z_recent = [a for a in z_anoms if a["end"] >= cutoff_24h]
            z_kwh = 0.0
            z_l = 0.0
            for a in z_recent:
                excess = max(0.0, float(a["excess"]))
                # Pro-rate multi-day incidents that began before the 24h cutoff
                if a["start"] < cutoff_24h:
                    try:
                        s_dt = datetime.fromisoformat(a["start"])
                        e_dt = datetime.fromisoformat(a["end"])
                        dur_h = max(0.25, (e_dt - s_dt).total_seconds() / 3600.0 + 0.25)
                        excess *= min(1.0, 24.0 / dur_h)
                    except ValueError:
                        pass
                if a["metric"] == "energy":
                    z_kwh += excess
                elif a["metric"] == "water":
                    z_l += excess
            inr_per_day = round(savings.measured_inr(z_kwh, z_l), 2)
            conf_pool = z_recent or z_anoms
            conf = "high" if any(a["confidence"] == "high" for a in conf_pool) else "review"
            priority_rows.append({"zone_id": zid, "inr_per_day": inr_per_day, "confidence": conf})

    priority_rows.sort(
        key=lambda r: r["inr_per_day"] * (1.0 if r["confidence"] == "high" else 0.7),
        reverse=True,
    )

    return {
        "as_of": as_of,
        "kpis": {
            "inr_wasted_today": round(inr_wasted_today, 2),
            "kwh_today": round(kwh_today, 2),
            "l_today": round(l_today, 1),
            "open_alerts": len(open_anoms),
            "inr_saved_by_wardens": round(inr_saved_by_wardens, 2),
        },
        "zones": zones_summary,
        "priority": priority_rows,
    }


def _real_join() -> dict[str, str]:
    port = os.environ.get("PORT", "8000")
    url = f"http://{_local_ip()}:{port}/"
    try:
        import segno

        qr = segno.make(url)
        buf = io.BytesIO()
        qr.save(buf, kind="svg", xmldecl=False, scale=4, border=1)
        svg = buf.getvalue().decode("utf-8")
    except ImportError:
        svg = (
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'>"
            "<rect width='10' height='10' fill='#fff'/>"
            "<rect x='1' y='1' width='3' height='3'/><rect x='6' y='1' width='3' height='3'/>"
            "<rect x='1' y='6' width='3' height='3'/></svg>"
        )
    return {"url": url, "qr_svg": svg}


@app.get("/api/health")
def health():
    return {"ok": True, "version": VERSION}


@app.get("/api/zones")
def zones():
    return real_or_fixture(db.get_zones, "zones.json", DB_PATH)


@app.get("/api/levels")
def levels():
    return real_or_fixture(list_levels, "levels.json") or fixture("levels.json")


@app.get("/api/readings")
def readings(zone_id: str = "LAB", metric: str = "energy", start: str | None = None, end: str | None = None):
    return real_or_fixture(_real_readings, "readings_lab_energy.json", zone_id, metric, start, end)


@app.get("/api/anomalies")
def anomalies(zone_id: str | None = None, since: str | None = None):
    return real_or_fixture(_real_anomalies, "anomalies.json", zone_id, since)


@app.get("/api/recommendations")
def recs():
    return real_or_fixture(recommend.recommendations, "recommendations.json", DB_PATH, OUT)


@app.get("/api/assumptions")
def assumptions():
    return savings.assumptions(out_dir=OUT)


@app.get("/api/summary")
def summary():
    return real_or_fixture(_real_summary, "summary.json")


@app.get("/api/analytics/{name}")
def analytics(name: str):
    if name not in {"scorecard", "montecarlo", "rl"}:
        raise HTTPException(status_code=404, detail=f"unknown analytics endpoint: {name}")
    if name == "montecarlo":
        return results.build_montecarlo(db_path=DB_PATH, out_dir=OUT)
    return real_or_fixture(_out, f"{name}.json", f"{name}.json")


@app.get("/api/model-card")
def model_card():
    return real_or_fixture(_out, "model_card.json", "models/model_card.json")


@app.get("/api/ghost/{night_id}")
def ghost(night_id: str):
    doc = results.load_ghost_file(night_id, OUT)
    if doc is not None:
        return doc
    return fixture("ghost_level5_seed42.json")


@app.get("/api/join")
def join():
    return real_or_fixture(_real_join, "join.json")


@app.get("/api/leaderboard")
def leaderboard(night_id: str | None = None):
    return real_or_fixture(db.get_leaderboard, "leaderboard.json", night_id, DB_PATH)


@app.get("/api/results/comparison")
def results_comparison(night_id: str = "level1"):
    try:
        return results.build_comparison(night_id, db_path=DB_PATH, out_dir=OUT)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"unknown night_id: {night_id}")


@app.get("/api/results/detection")
def results_detection():
    return results.build_detection(out_dir=OUT)


@app.get("/api/forecast")
def forecast(zone_id: str | None = None, metric: str | None = None):
    doc = real_or_fixture(_out, "forecast.json", "forecast.json")
    zones_list = doc.get("zones", [])
    if zone_id:
        zones_list = [z for z in zones_list if z.get("zone_id") == zone_id]
    if metric:
        zones_list = [z for z in zones_list if z.get("metric") == metric]
    return {
        "as_of": doc.get("as_of"),
        "horizon_hours": doc.get("horizon_hours"),
        "basis": doc.get("basis"),
        "zones": zones_list,
    }


@app.post("/api/admin/reset")
def admin_reset(request: Request):
    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=403, detail="admin reset allowed from 127.0.0.1 only")
    sessions_cleared = len(sessions.SESSIONS)
    sessions.SESSIONS.clear()
    decisions_deleted = db.clear_decisions(db_path=DB_PATH)
    return {
        "ok": True,
        "sessions_cleared": sessions_cleared,
        "decisions_deleted": decisions_deleted,
    }


@app.post("/api/sessions")
def create_session(body: dict):
    if "seed" in body and body["seed"] is not None:
        night = random_night(int(body["seed"]))
    else:
        night = real_or_fixture(load_night, "night_level1.json", body.get("level_id", "level1"))
    s = sessions.create(
        night,
        body.get("mode", "assisted"),
        body.get("player", "Warden"),
        use_mock=bool(body.get("mock", False)),
    )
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
        await ws.close(code=4404)
        return
    speed = {"v": SECONDS_PER_STEP}

    async def pump():
        while True:
            if not s.paused:
                for m in s.tick():
                    await ws.send_json(m)
                    if m["type"] == "report":
                        sessions.SESSIONS.pop(session_id, None)
                        return
            await asyncio.sleep(speed["v"])

    task = asyncio.create_task(pump())
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(msg, dict):
                continue
            t = msg.get("type")
            if t == "action":
                device_id = msg.get("device_id")
                action = msg.get("action")
                if not isinstance(device_id, str) or not isinstance(action, str) or action not in ACTIONS:
                    continue
                o = s.act(device_id, action)
                await ws.send_json(o)
                delta_kw = float(getattr(s, "last_delta_kw", 0.0))
                await broadcast(
                    {
                        "type": "feed",
                        "clock": o["clock"],
                        "zone_id": o["zone_id"],
                        "text": f"{s.player}: {action.replace('_', ' ')} on {device_id}",
                        "delta_kw": delta_kw,
                        "session_id": s.id,
                    }
                )
                await broadcast(s.zone_status(o["zone_id"]))
            elif t == "speed":
                try:
                    speed["v"] = max(0.05, float(msg.get("seconds_per_step", SECONDS_PER_STEP)))
                except (TypeError, ValueError):
                    continue
            elif t == "pause":
                s.paused = True
            elif t == "resume":
                s.paused = False
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        sessions.SESSIONS.pop(session_id, None)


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
app.mount("/fixtures", StaticFiles(directory=FIXTURES), name="fixtures")
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
