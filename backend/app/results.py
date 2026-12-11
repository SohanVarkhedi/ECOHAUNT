"""Results dashboard builders: night comparison and merged detection accuracy. Owner: Siddharth."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import db, savings
from .fixtures import fixture
from .game.world import World, load_night, random_night


def _load_night_by_id(night_id: str) -> dict[str, Any]:
    if night_id.startswith("seed") and night_id[4:].lstrip("-").isdigit():
        return random_night(int(night_id[4:]))
    return load_night(night_id)


def _simulate_policy(night: dict[str, Any], policy: str) -> dict[str, Any]:
    """Run a deterministic headless World play for missing rookie, assisted, or ai_warden entries."""
    w = World(night)
    faults = [e for e in w._events if e["scenario"] != "genuine"]
    acted: set[str] = set()
    cur_zone = "CABIN"

    # Precompute target step per fault according to policy
    target_step: dict[str, int] = {}
    for ev in sorted(faults, key=lambda e: e["_start_step"]):
        span = max(1, ev["_end_step"] - ev["_start_step"])
        walk = w.distance(cur_zone, ev["zone_id"])
        if policy == "rookie":
            delay = max(4, span // 2)
        elif policy == "assisted":
            delay = min(max(2, walk + 1), max(1, span - 1))
        else:  # ai_warden
            delay = min(max(1, walk), max(1, span - 1))
        target_step[ev["event_id"]] = min(ev["_end_step"] - 1, ev["_start_step"] + delay)
        cur_zone = ev["zone_id"]

    while True:
        try:
            t = w.step()
        except StopIteration:
            break
        step = t["step"]
        for ev in faults:
            eid = ev["event_id"]
            if eid in acted:
                continue
            if step == target_step[eid] and ev["device_ids"]:
                if policy == "rookie" and ev.get("ok_actions"):
                    action = ev["ok_actions"][0]
                else:
                    action = ev["best_action"]
                w.apply_action(ev["device_ids"][0], action)
                acted.add(eid)

    rep = w.report()
    totals = rep["totals"]
    return {
        "inr_wasted": round(float(totals["inr_wasted"]), 2),
        "kwh_wasted": round(float(w._kwh_wasted), 2),
        "l_wasted": round(float(w._l_wasted), 1),
        "inr_saved": round(float(totals["inr_saved"]), 2),
        "points": round(float(totals["points"]), 2),
    }


def _replay_ghost(night: dict[str, Any], ghost_doc: dict[str, Any], base_inr: float, base_kwh: float, base_l: float) -> dict[str, Any]:
    """Replay a ghost file's recorded actions on World to get wasted kWh/L alongside ghost score."""
    w = World(night)
    actions_by_step: dict[int, list[dict[str, Any]]] = {}
    for act in ghost_doc.get("actions", []):
        actions_by_step.setdefault(int(act["step"]), []).append(act)

    while True:
        try:
            t = w.step()
        except StopIteration:
            break
        for act in actions_by_step.get(t["step"], []):
            w.apply_action(act["device_id"], act["action"])

    score = ghost_doc.get("score") or {}
    rep = w.report()
    totals = rep["totals"]
    inr_saved = round(float(score.get("inr_saved", totals["inr_saved"])), 2)
    points = round(float(score.get("points", totals["points"])), 2)
    inr_wasted = round(max(0.0, base_inr - inr_saved), 2)
    kwh_wasted = round(min(base_kwh, float(w._kwh_wasted)), 2)
    l_wasted = round(min(base_l, float(w._l_wasted)), 1)
    return {
        "inr_wasted": inr_wasted,
        "kwh_wasted": kwh_wasted,
        "l_wasted": l_wasted,
        "inr_saved": inr_saved,
        "points": points,
    }


def load_ghost_file(night_id: str, out_dir: Path) -> dict[str, Any] | None:
    """Return parsed data_engine/out/ghost_<night_id>.json if present, else None."""
    ghost_file = out_dir / f"ghost_{night_id}.json"
    if ghost_file.exists():
        return json.loads(ghost_file.read_text(encoding="utf-8"))
    return None


def build_comparison(night_id: str, db_path: Path, out_dir: Path) -> dict[str, Any]:
    """Build 4-bar comparison (nobody, rookie, assisted, ai_warden) for one night."""
    night = _load_night_by_id(night_id)
    w_base = World(night)
    base_rep = w_base.report()["baseline_if_nobody"]
    base_inr = round(float(base_rep["inr_wasted"]), 2)
    base_kwh = round(float(base_rep["kwh"]), 2)
    base_l = round(float(base_rep["l"]), 1)

    entries: list[dict[str, Any]] = [
        {
            "key": "nobody",
            "label": "Nobody on duty",
            "source": "baseline",
            "inr_wasted": base_inr,
            "kwh_wasted": base_kwh,
            "l_wasted": base_l,
            "inr_saved": 0.0,
            "points": 0.0,
        }
    ]

    for mode, label in [("rookie", "Rookie human"), ("assisted", "Assisted human")]:
        best = db.get_best_session_run(night["night_id"], mode, db_path=db_path)
        if best is not None:
            entries.append(
                {
                    "key": mode,
                    "label": label,
                    "source": "decisions",
                    "inr_wasted": round(max(0.0, base_inr - best["inr_saved"]), 2),
                    "kwh_wasted": round(max(0.0, base_kwh - best["kwh_saved"]), 2),
                    "l_wasted": round(max(0.0, base_l - best["l_saved"]), 1),
                    "inr_saved": round(best["inr_saved"], 2),
                    "points": round(best["points"], 2),
                }
            )
        else:
            sim = _simulate_policy(night, mode)
            entries.append({"key": mode, "label": label, "source": "simulated", **sim})

    ghost_doc = load_ghost_file(night["night_id"], out_dir)
    if ghost_doc is not None:
        g = _replay_ghost(night, ghost_doc, base_inr, base_kwh, base_l)
        entries.append({"key": "ai_warden", "label": "AI warden", "source": "ghost", **g})
    else:
        sim_ai = _simulate_policy(night, "ai_warden")
        entries.append({"key": "ai_warden", "label": "AI warden", "source": "simulated", **sim_ai})

    return {
        "night_id": night["night_id"],
        "title": night.get("title", night["night_id"]),
        "entries": entries,
    }


def build_detection(out_dir: Path) -> dict[str, Any]:
    """Merge Sohan's scorecard.json + model_card.json per_zone accuracy, with fixture fallbacks."""
    sc_path = out_dir / "scorecard.json"
    mc_path = out_dir / "models" / "model_card.json"

    sc = json.loads(sc_path.read_text(encoding="utf-8")) if sc_path.exists() else fixture("scorecard.json")
    card = json.loads(mc_path.read_text(encoding="utf-8")) if mc_path.exists() else fixture("model_card.json")
    baseline = card.get("baseline") or {}

    return {
        "model_version": str(card.get("version", "unknown")),
        "baseline_model": str(baseline.get("model", "unknown")),
        "false_alarms_per_week": float(sc.get("false_alarms_per_week", 0.0)),
        "scenarios": list(sc.get("scenarios", [])),
        "per_zone": list(baseline.get("per_zone", [])),
        "ablation": list(sc.get("ablation", [])),
    }


def build_montecarlo(db_path: Path, out_dir: Path, top_n: int = 5) -> dict[str, Any]:
    """Return 3-policy Monte Carlo semester distributions enriched with top incidents (P10/P50/P90)."""
    mc_path = out_dir / "montecarlo.json"
    if mc_path.exists():
        doc = json.loads(mc_path.read_text(encoding="utf-8"))
    else:
        doc = fixture("montecarlo.json")

    if "top_incidents" in doc and not (out_dir / "anomalies.json").exists() and not Path(db_path).exists():
        return doc

    try:
        anoms = db.load_anomalies(db_path=db_path, out_dir=out_dir)
    except FileNotFoundError:
        doc.setdefault("top_incidents", fixture("montecarlo.json").get("top_incidents", []))
        return doc

    scored_incidents: list[dict[str, Any]] = []
    for idx, inc in enumerate(anoms, start=1):
        if inc.get("acknowledged"):
            continue
        excess = max(0.0, float(inc.get("excess", 0.0)))
        if excess <= 0.0:
            continue
        is_energy = inc["metric"] == "energy"
        kwh = excess if is_energy else 0.0
        litres = excess if not is_energy else 0.0
        est = savings.estimate_annual_savings(
            kwh_per_event=kwh,
            l_per_event=litres,
            label=inc["label"],
            seed=idx,
        )
        scored_incidents.append(
            {
                "anomaly_id": inc["anomaly_id"],
                "zone_id": inc["zone_id"],
                "metric": inc["metric"],
                "label": inc["label"],
                "start": inc["start"],
                "end": inc["end"],
                "excess": round(excess, 4),
                "measured_inr": savings.measured_inr(kwh, litres),
                "estimated_annual_inr": est["inr"],
                "estimated_annual_kwh": est["kwh"],
                "estimated_annual_l": est["l"],
            }
        )

    scored_incidents.sort(key=lambda r: r["estimated_annual_inr"]["p50"], reverse=True)
    doc["top_incidents"] = scored_incidents[:top_n]
    return doc
