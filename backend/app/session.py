"""Game sessions. Owner: Siddharth.

A Session wraps backend.app.game.world.World + Sohan's data_engine.models.detector.Detector.stream():
  every step: meters = world.step(); add expected + alerts from detector; push tick/alert over WS
  on action:  outcome = world.apply_action(); write decisions row; push outcome; broadcast console feed
  at end:     push report (with ghost score if mode == "ghost")
MockSession is kept behind a flag for fallback/testing.
"""
from __future__ import annotations

import copy
import json
import uuid
from typing import Any

from data_engine.models.detector import Detector
from data_engine.physics import STEP_HOURS, STEP_MINUTES

from . import db
from .config import OUT
from .fixtures import fixture
from .game.world import World, _load_school_config
from .recommend import explanation_for


def _load_ghost(night_id: str) -> dict[str, Any]:
    p = OUT / f"ghost_{night_id}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return fixture("ghost_level5_seed42.json")


class MockSession:
    """Fixture-replaying session kept behind a flag for fallback/testing."""

    def __init__(self, night: dict[str, Any], mode: str = "assisted", player: str = "Warden"):
        self.id = "S-" + uuid.uuid4().hex[:4]
        self.night, self.mode, self.player = night, mode, player
        self.step = 0
        self.paused = False
        self.last_delta_kw: float = 0.0

    def clock(self) -> str:
        m = (18 * 60 + self.step * 15) % (24 * 60)
        return f"{m // 60:02d}:{m % 60:02d}"

    def tick(self) -> list[dict[str, Any]]:
        msgs = []
        t = copy.deepcopy(fixture("ws_tick.json"))
        t.update(session_id=self.id, clock=self.clock(), step=self.step)
        msgs.append(t)
        if self.step == 8 and self.mode != "rookie":
            a = fixture("ws_alert.json")
            a["clock"] = self.clock()
            msgs.append(a)
        if self.step >= 48:
            r = copy.deepcopy(fixture("ws_report.json"))
            r["session_id"] = self.id
            r["night_id"] = self.night.get("night_id", r.get("night_id", "level1"))
            msgs.append(r)
        self.step += 1
        return msgs

    def act(self, device_id: str, action: str) -> dict[str, Any]:
        o = fixture("ws_outcome.json")
        o.update(clock=self.clock(), device_id=device_id, action=action)
        return o

    def zone_status(self, zone_id: str) -> dict[str, Any]:
        return {
            "type": "zone_update",
            "zone_id": zone_id,
            "status": "normal",
            "ratio": 1.0,
            "energy_kwh": 0.2,
            "expected_kwh": 0.2,
        }


class Session:
    """Live game session combining World, Detector.stream(), ghost overlay, and DB logging."""

    def __init__(
        self,
        night: dict[str, Any],
        mode: str = "assisted",
        player: str = "Warden",
        detector: Detector | None = None,
    ):
        self.id = "S-" + uuid.uuid4().hex[:4]
        self.night = night
        self.mode = mode
        self.player = player
        self.paused = False

        self.world = World(night)
        self.detector = detector or Detector.load()
        self.stream = self.detector.stream()

        self._alert_seq = 0
        self._active_alerts: dict[tuple[str, str], str] = {}  # (zone_id, metric) -> alert_id
        self._last_zone_state: dict[str, dict[str, Any]] = {}
        self.last_delta_kw: float = 0.0
        self._recorded_events: set[str] = set()
        self._report_recorded: bool = False

        zones_cfg = _load_school_config()
        self._zone_metrics: dict[str, list[str]] = {
            z["zone_id"]: list(z.get("metrics", [])) for z in zones_cfg
        }
        self._zone_centers: dict[str, tuple[int, int]] = {}
        for z in zones_cfg:
            m = z.get("map") or {"x": 0, "y": 0, "w": 2, "h": 2}
            self._zone_centers[z["zone_id"]] = (
                int(m["x"] + m["w"] // 2),
                int(m["y"] + m["h"] // 2),
            )

        self._ghost_data: dict[str, Any] | None = (
            _load_ghost(night["night_id"]) if mode == "ghost" else None
        )

    def _ghost_pos(self, step: int) -> dict[str, Any] | None:
        if not self._ghost_data:
            return None
        path = self._ghost_data.get("path") or []
        zone_id = "CABIN"
        for entry in path:
            if int(entry.get("step", 0)) <= step:
                zone_id = entry["zone_id"]
            else:
                break
        cx, cy = self._zone_centers.get(zone_id, (47, 25))
        return {"zone_id": zone_id, "x": cx, "y": cy}

    def _next_alert_id(self) -> str:
        self._alert_seq += 1
        return f"A{self._alert_seq:04d}"

    def _zone_alert_id(self, zone_id: str) -> str | None:
        if self.mode == "rookie":
            return None
        return (
            self._active_alerts.get((zone_id, "energy"))
            or self._active_alerts.get((zone_id, "water"))
            or None
        )

    def build_report(self) -> dict[str, Any]:
        rep = self.world.report()
        rep["type"] = "report"
        rep["session_id"] = self.id
        rep["night_id"] = self.world.night_id
        rep["player"] = self.player
        rep["mode"] = self.mode
        if self._ghost_data:
            rep["ghost"] = self._ghost_data.get("score")
        if not self._report_recorded:
            self._report_recorded = True
            for it in rep.get("items", []):
                eid = str(it.get("event_id", ""))
                if eid.startswith("NONE-") or eid in self._recorded_events:
                    continue
                self._recorded_events.add(eid)
                db.insert_decision(
                    {
                        "session_id": self.id,
                        "player": self.player,
                        "mode": self.mode,
                        "night_id": self.world.night_id,
                        "clock": "06:00",
                        "zone_id": it["zone_id"],
                        "device_id": f"DAWN-{eid}",
                        "action": "leave_on",
                        "result": it["result"],
                        "points": it["points"],
                        "kwh_saved": 0.0,
                        "l_saved": 0.0,
                        "inr_saved": 0.0,
                    }
                )
        return rep

    def tick(self) -> list[dict[str, Any]]:
        try:
            w_tick = self.world.step()
        except StopIteration:
            return [self.build_report()]

        msgs: list[dict[str, Any]] = []
        alerts: list[dict[str, Any]] = []
        base_ctx = {
            "hour": w_tick["hour"],
            "day_type": w_tick["day_type"],
            "outdoor_temp_c": w_tick["outdoor_temp_c"],
            "clock": w_tick["clock"],
        }

        zones_payload: list[dict[str, Any]] = []
        for z in w_tick["zones"]:
            zid = z["zone_id"]
            metrics = self._zone_metrics.get(zid, ["energy"])
            ctx = base_ctx | {"occupancy": z["occupancy"], "scheduled": z["scheduled"]}

            expected_kwh: float | None = None
            water_l: float | None = None
            expected_l: float | None = None

            if "energy" in metrics:
                res_e = self.stream.update(zid, "energy", z["energy_kwh"], ctx)
                expected_kwh = round(float(res_e["expected"]), 4)
                if res_e.get("new_alert"):
                    if self.mode != "rookie":
                        aid = self._next_alert_id()
                        self._active_alerts[(zid, "energy")] = aid
                        alerts.append(
                            {
                                "type": "alert",
                                "alert_id": aid,
                                "clock": w_tick["clock"],
                                "zone_id": zid,
                                "metric": "energy",
                                "actual": round(float(z["energy_kwh"]), 3),
                                "expected": expected_kwh,
                                "robust_z": round(float(res_e.get("robust_z", 0.0)), 2),
                                "iforest": bool(res_e.get("iforest", False)),
                                "confidence": res_e.get("confidence") or "review",
                                "label": res_e.get("label") or "unusual",
                                "message": explanation_for(
                                    zid,
                                    "energy",
                                    float(z["energy_kwh"]),
                                    expected_kwh,
                                    res_e.get("label"),
                                    w_tick["clock"],
                                    occupied=z["occupancy"] > 0,
                                    scheduled=bool(z["scheduled"]),
                                ),
                            }
                        )
                elif not res_e.get("flag"):
                    self._active_alerts.pop((zid, "energy"), None)

            if "water" in metrics:
                water_l = z["water_l"]
                res_w = self.stream.update(zid, "water", z["water_l"], ctx)
                expected_l = round(float(res_w["expected"]), 2)
                if res_w.get("new_alert"):
                    if self.mode != "rookie":
                        aid = self._next_alert_id()
                        self._active_alerts[(zid, "water")] = aid
                        alerts.append(
                            {
                                "type": "alert",
                                "alert_id": aid,
                                "clock": w_tick["clock"],
                                "zone_id": zid,
                                "metric": "water",
                                "actual": round(float(z["water_l"]), 2),
                                "expected": expected_l,
                                "robust_z": round(float(res_w.get("robust_z", 0.0)), 2),
                                "iforest": bool(res_w.get("iforest", False)),
                                "confidence": res_w.get("confidence") or "review",
                                "label": res_w.get("label") or "unusual",
                                "message": explanation_for(
                                    zid,
                                    "water",
                                    float(z["water_l"]),
                                    expected_l,
                                    res_w.get("label"),
                                    w_tick["clock"],
                                    occupied=z["occupancy"] > 0,
                                    scheduled=bool(z["scheduled"]),
                                ),
                            }
                        )
                elif not res_w.get("flag"):
                    self._active_alerts.pop((zid, "water"), None)

            zone_alert_id = self._zone_alert_id(zid)

            z_entry = {
                "zone_id": zid,
                "energy_kwh": z["energy_kwh"],
                "expected_kwh": expected_kwh if expected_kwh is not None else 0.0,
                "water_l": water_l,
                "expected_l": expected_l,
                "occupancy": z["occupancy"],
                "scheduled": bool(z["scheduled"]),
                "alert_id": zone_alert_id,
            }
            zones_payload.append(z_entry)
            self._last_zone_state[zid] = z_entry

        devices_payload = [
            {
                "device_id": d["device_id"],
                "on": d["on"],
                "kw": d["kw"],
                "flow_lpm": d["flow_lpm"],
            }
            for d in self.world.devices()
        ]

        tick_msg = {
            "type": "tick",
            "session_id": self.id,
            "clock": w_tick["clock"],
            "step": w_tick["step"],
            "zones": zones_payload,
            "devices": devices_payload,
            "score": self.world.score(),
            "ghost": self._ghost_pos(w_tick["step"]),
        }
        msgs.append(tick_msg)
        msgs.extend(alerts)
        return msgs

    def act(self, device_id: str, action: str) -> dict[str, Any]:
        kw_before_all = sum(d["kw"] for d in self.world.devices() if d["on"])
        outcome = self.world.apply_action(device_id, action)
        outcome["type"] = "outcome"
        zid = outcome["zone_id"]
        devs_after = self.world.devices()
        kw_after_all = sum(d["kw"] for d in devs_after if d["on"])
        self.last_delta_kw = round(kw_after_all - kw_before_all, 3)

        # Update cached zone state with post-action meter values so zone_update reflects the fix
        zone_devs_after = [d for d in devs_after if d["zone_id"] == zid and d["on"]]
        post_energy_kwh = round(sum(d["kw"] for d in zone_devs_after) * STEP_HOURS, 4)
        post_water_l = round(sum(d["flow_lpm"] for d in zone_devs_after) * STEP_MINUTES, 2)
        z_state = dict(self._last_zone_state.get(zid) or {"zone_id": zid, "expected_kwh": 0.0})
        z_state["energy_kwh"] = post_energy_kwh
        if "water" in self._zone_metrics.get(zid, []):
            z_state["water_l"] = post_water_l
        self._last_zone_state[zid] = z_state

        if outcome["result"] in ("fixed_right", "partial_fix") and action != "leave_on":
            if outcome.get("kwh_saved", 0.0) > 0 or outcome.get("l_saved", 0.0) == 0:
                self._active_alerts.pop((zid, "energy"), None)
            if outcome.get("l_saved", 0.0) > 0:
                self._active_alerts.pop((zid, "water"), None)

        if outcome["points"] != 0.0 or outcome["kwh_saved"] != 0.0 or outcome["l_saved"] != 0.0:
            eid = str(outcome.get("event_id", ""))
            if eid and not eid.startswith("NONE-"):
                self._recorded_events.add(eid)
            db.insert_decision(
                {
                    "session_id": self.id,
                    "player": self.player,
                    "mode": self.mode,
                    "night_id": self.world.night_id,
                    "clock": outcome["clock"],
                    "zone_id": outcome["zone_id"],
                    "device_id": device_id,
                    "action": action,
                    "result": outcome["result"],
                    "points": outcome["points"],
                    "kwh_saved": outcome["kwh_saved"],
                    "l_saved": outcome["l_saved"],
                    "inr_saved": outcome["inr_effect"],
                }
            )
        return outcome

    def zone_status(self, zone_id: str) -> dict[str, Any]:
        """Build a ws_zone_update message for the console broadcast."""
        z = self._last_zone_state.get(zone_id) or {}
        energy = float(z.get("energy_kwh", 0.0))
        expected = float(z.get("expected_kwh", 0.0))
        ratio = round(energy / expected, 2) if expected > 1e-6 else 1.0
        status = "alert" if self._zone_alert_id(zone_id) else "normal"
        return {
            "type": "zone_update",
            "zone_id": zone_id,
            "status": status,
            "ratio": ratio,
            "energy_kwh": round(energy, 3),
            "expected_kwh": round(expected, 3),
        }


SESSIONS: dict[str, Session | MockSession] = {}


def create(
    night: dict[str, Any],
    mode: str = "assisted",
    player: str = "Warden",
    use_mock: bool = False,
) -> Session | MockSession:
    s: Session | MockSession = MockSession(night, mode, player) if use_mock else Session(night, mode, player)
    SESSIONS[s.id] = s
    return s
