"""Results dashboard builders: night comparison, merged detection accuracy, and Monte Carlo. Owner: Siddharth."""
from __future__ import annotations

import copy
import json
import random
from pathlib import Path
from typing import Any

from data_engine import ARTIFACTS
from data_engine.analytics import rl_agent
from data_engine.models.detector import Detector

from . import db, savings
from .fixtures import fixture
from .game.world import World, load_night, random_night

_DETECTOR_CACHE: Detector | None = None
_QTABLE_CACHE: dict[str, dict[Any, Any]] = {}
_COMPARISON_CACHE: dict[tuple[str, str], dict[str, Any]] = {}


def clear_comparison_cache() -> None:
    """Clear cached headless comparison runs (useful for tests)."""
    _COMPARISON_CACHE.clear()


def _detector() -> Detector:
    global _DETECTOR_CACHE
    if _DETECTOR_CACHE is None:
        _DETECTOR_CACHE = Detector.load()
    return _DETECTOR_CACHE


def _resolve_qtable_path(out_dir: Path) -> Path | None:
    for cand in (out_dir / "rl_qtable.json", ARTIFACTS / "rl_qtable.json"):
        if cand.exists():
            return cand
    return None


def _load_qtable(path: Path | None) -> dict[Any, Any] | None:
    if path is None or not path.exists():
        return None
    key = str(path.resolve())
    if key not in _QTABLE_CACHE:
        _QTABLE_CACHE[key] = rl_agent.load_qtable(path)
    return _QTABLE_CACHE[key]


def _load_night_by_id(night_id: str) -> dict[str, Any]:
    if night_id.startswith("seed") and night_id[4:].lstrip("-").isdigit():
        return random_night(int(night_id[4:]))
    return load_night(night_id)


def _run_policy_on_night(
    night: dict[str, Any],
    det: Detector,
    Q: dict[Any, Any] | None,
    policy: str,
    seed: int,
    exp_map: dict[tuple[str, str, int], float],
    base_map: dict[tuple[str, str, int], tuple[str | None, str | None]],
) -> dict[str, Any]:
    """Run Sohan's exact rl_agent policy ('random', 'greedy', or 'q') headlessly on the real World."""
    w = World(night)
    obs = rl_agent._ZoneObserver.__new__(rl_agent._ZoneObserver)
    obs.det = det
    obs.stream = det.stream()
    obs.expected = exp_map
    obs.base = base_map
    obs.mitigated = set()
    obs.confidence = {z: None for z in rl_agent.METER_ZONES}
    obs.label = {z: None for z in rl_agent.METER_ZONES}
    obs.metric = {z: None for z in rl_agent.METER_ZONES}

    warden_zone = "CABIN"
    rng = random.Random(seed)
    while True:
        try:
            t = w.step()
        except StopIteration:
            break
        step = t["step"]
        obs.observe(t)

        if policy == "random":
            action = rng.choice(rl_agent.ACTIONS)
        elif policy == "greedy":
            worst_zone = max(rl_agent.METER_ZONES, key=lambda z: rl_agent.CONF_CODE.get(obs.confidence.get(z), 0))
            if rl_agent.CONF_CODE.get(obs.confidence.get(worst_zone), 0) == 0:
                action = "inspect"
            elif warden_zone == worst_zone:
                action = "fix"
            else:
                action = f"goto_{worst_zone}"
        else:  # "q" (trained Q-learning table, eps = 0)
            state = rl_agent._encode_state(warden_zone, obs.confidence, obs.confidence, step)
            if Q is not None and state in Q:
                action = max(Q[state], key=Q[state].get)
            else:
                action = rng.choice(rl_agent.ACTIONS)

        _, warden_zone = rl_agent._apply_action(w, action, warden_zone, obs, step, [], [])

    rep = w.report()
    totals = rep["totals"]
    return {
        "inr_wasted": round(float(totals["inr_wasted"]), 2),
        "kwh_wasted": round(float(w._kwh_wasted), 2),
        "l_wasted": round(float(w._l_wasted), 1),
        "inr_saved": round(float(totals["inr_saved"]), 2),
        "points": round(float(totals["points"]), 2),
    }


def _compute_night_policies(night: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """Compute (and cache per night_id) baseline, random rookie, greedy rule, and trained Q-learning runs."""
    qpath = _resolve_qtable_path(out_dir)
    cache_key = (str(night["night_id"]), str(qpath.resolve()) if qpath else "")
    cached = _COMPARISON_CACHE.get(cache_key)
    if cached is not None:
        return copy.deepcopy(cached)

    w_base = World(night)
    base_rep = w_base.report()["baseline_if_nobody"]
    base_inr = round(float(base_rep["inr_wasted"]), 2)
    base_kwh = round(float(base_rep["kwh"]), 2)
    base_l = round(float(base_rep["l"]), 1)

    det = _detector()
    Q = _load_qtable(qpath)
    seed = int(night.get("seed", 42))

    # Batch-score the action-free probe once for this night; shared read-only across the 3 policies.
    base_df = rl_agent._probe_night(night)
    base_scored = rl_agent._score_night(base_df, det)
    exp_map = {(r.zone_id, r.metric, r.step): r.expected for r in base_scored.itertuples()}
    base_map = {(r.zone_id, r.metric, r.step): (r.confidence, r.label) for r in base_scored.itertuples()}

    rookie = _run_policy_on_night(night, det, None, "random", seed, exp_map, base_map)
    greedy = _run_policy_on_night(night, det, None, "greedy", seed, exp_map, base_map)
    ai = _run_policy_on_night(night, det, Q, "q", seed, exp_map, base_map)

    result = {
        "night_id": night["night_id"],
        "title": night.get("title", night["night_id"]),
        "baseline": {
            "inr_wasted": base_inr,
            "kwh_wasted": base_kwh,
            "l_wasted": base_l,
        },
        "computed": {
            "nobody": {
                "key": "nobody",
                "label": "Nobody on duty",
                "source": "computed",
                "inr_wasted": base_inr,
                "kwh_wasted": base_kwh,
                "l_wasted": base_l,
                "inr_saved": 0.0,
                "points": 0.0,
            },
            "rookie": {
                "key": "rookie",
                "label": "Rookie (random)",
                "source": "computed",
                **rookie,
            },
            "greedy": {
                "key": "greedy",
                "label": "Greedy rule",
                "source": "computed",
                **greedy,
            },
            "ai_warden": {
                "key": "ai_warden",
                "label": "AI warden (Q-learning)",
                "source": "computed",
                **ai,
            },
        },
    }
    _COMPARISON_CACHE[cache_key] = result
    return copy.deepcopy(result)


def load_ghost_file(night_id: str, out_dir: Path) -> dict[str, Any] | None:
    """Return parsed data_engine/out/ghost_<night_id>.json if present, else None."""
    ghost_file = out_dir / f"ghost_{night_id}.json"
    if ghost_file.exists():
        return json.loads(ghost_file.read_text(encoding="utf-8"))
    return None


def build_comparison(night_id: str, db_path: Path, out_dir: Path) -> dict[str, Any]:
    """Build comparison for one exact night: computed policies (nobody, rookie, greedy, AI warden) + recorded player run."""
    night = _load_night_by_id(night_id)
    comp = _compute_night_policies(night, out_dir)
    base = comp["baseline"]
    c = comp["computed"]

    entries: list[dict[str, Any]] = [
        c["nobody"],
        c["rookie"],
        c["greedy"],
    ]

    best = db.get_best_session_run(night["night_id"], mode=None, db_path=db_path)
    if best is not None:
        entries.append(
            {
                "key": "assisted",
                "label": "You",
                "source": "recorded",
                "inr_wasted": round(max(0.0, base["inr_wasted"] - best["inr_saved"]), 2),
                "kwh_wasted": round(max(0.0, base["kwh_wasted"] - best["kwh_saved"]), 2),
                "l_wasted": round(max(0.0, base["l_wasted"] - best["l_saved"]), 1),
                "inr_saved": round(best["inr_saved"], 2),
                "points": round(best["points"], 2),
            }
        )

    entries.append(c["ai_warden"])

    return {
        "night_id": comp["night_id"],
        "title": comp["title"],
        "entries": entries,
    }


def build_detection(out_dir: Path) -> dict[str, Any]:
    """Merge Sohan's scorecard.json + model_card.json per_zone accuracy without dropping scorecard keys."""
    sc_path = out_dir / "scorecard.json"
    mc_path = out_dir / "models" / "model_card.json"

    sc = json.loads(sc_path.read_text(encoding="utf-8")) if sc_path.exists() else fixture("scorecard.json")
    card = json.loads(mc_path.read_text(encoding="utf-8")) if mc_path.exists() else fixture("model_card.json")
    baseline = card.get("baseline") or {}

    merged = dict(sc)
    merged["model_version"] = str(card.get("version", sc.get("model_version", "unknown")))
    merged["baseline_model"] = str(baseline.get("model", sc.get("baseline_model", "unknown")))
    merged["false_alarms_per_week"] = float(sc.get("false_alarms_per_week", 0.0))
    merged["scenarios"] = list(sc.get("scenarios", []))
    merged["per_zone"] = list(baseline.get("per_zone", sc.get("per_zone", [])))
    merged["ablation"] = list(sc.get("ablation", []))
    return merged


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
