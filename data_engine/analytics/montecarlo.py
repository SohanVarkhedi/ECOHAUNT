"""analytics.montecarlo. Owner: Sohan. Contract: CONTRACTS.md sections 3 and 6.

run()              -> writes data_engine/out/montecarlo.json (1,000 semesters x 3 policies)
                       and data_engine/out/assumptions.json (contracts/fixtures/assumptions.json shape)
savings_range()     -> P10/P50/P90 estimated annual savings for one anomaly (Backend calls this)
measured_savings()  -> actual (not simulated) savings already banked, kept separate from "estimated"

All sampling ranges come from config/school.yaml's "assumptions" key -- never hardcoded here, and
never read from ground_truth (that stays in analytics.evaluate, for grading only).
"""
import json

import numpy as np
import pandas as pd
import yaml

from .. import CONFIG, OUT

SEMESTER_WEEKS = 16
HISTORY_WEEKS = 8  # data_engine.simulate.generate_history's default


def _assumptions() -> dict:
    return yaml.safe_load(CONFIG.read_text())["assumptions"]


def _sample(rng: np.random.Generator, spec, size: int) -> np.ndarray:
    """spec is either [lo, hi] (sample ~Uniform) or a single scalar (constant)."""
    if isinstance(spec, (list, tuple)):
        lo, hi = spec
        return rng.uniform(lo, hi, size=size)
    return np.full(size, float(spec))


def _pct(x: np.ndarray) -> dict:
    p10, p50, p90 = np.percentile(x, [10, 50, 90])
    return {"p10": round(float(p10), 2), "p50": round(float(p50), 2), "p90": round(float(p90), 2)}


def savings_range(anomaly: dict, n: int = 10000, seed: int = 42) -> dict:
    """anomaly: one incident like data_engine/out/anomalies.json's entries (needs metric,
    excess, label; "excess" is that incident's own observed total, used here as a stand-in for
    its daily recurrence rate). Estimated annual savings if this kind of issue recurs and gets
    fixed at the rates in config/school.yaml's assumptions -- "estimated", not measured."""
    a = _assumptions()
    rng = np.random.default_rng(seed)
    label = anomaly.get("label") or "unusual"
    metric = anomaly["metric"]
    excess = max(0.0, anomaly.get("excess", anomaly.get("actual", 0) - anomaly.get("expected", 0)))

    duration = _sample(rng, a["duration_until_fixed_days"].get(label, a["duration_until_fixed_days"]["unusual"]), n)
    recurrence = _sample(rng, a["recurrence_per_year"].get(label, a["recurrence_per_year"]["unusual"]), n)
    fix_rate = _sample(rng, a["fix_rate"], n)
    tariff = _sample(rng, a["tariff_inr_per_kwh"], n)
    water_cost = _sample(rng, a["water_cost_inr_per_kl"], n)

    # Each recurrence of this issue wastes at roughly this excess rate for `duration` days before
    # someone acts on it; `fix_rate` scales how much of that waste is actually eliminated once caught.
    annual_units = excess * duration * recurrence * fix_rate

    if metric == "energy":
        kwh, l = annual_units, np.zeros(n)
        inr = kwh * tariff
    else:
        kwh, l = np.zeros(n), annual_units
        inr = (l / 1000.0) * water_cost

    return {"kwh": _pct(kwh), "l": _pct(l), "inr": _pct(inr), "kind": "estimated"}


def measured_savings(scored: pd.DataFrame) -> dict:
    """Actual savings already banked: sum(actual - expected) over flagged intervals the detector
    caught and (per the game/ops loop) got fixed. Kept separate from savings_range's "estimated"."""
    flagged = scored[scored["flag"]]
    excess = flagged["value"] - flagged["expected"]
    kwh = float(excess[flagged["metric"] == "energy"].clip(lower=0).sum())
    l = float(excess[flagged["metric"] == "water"].clip(lower=0).sum())
    a = _assumptions()
    tariff_mid = sum(a["tariff_inr_per_kwh"]) / 2
    water_cost_mid = sum(a["water_cost_inr_per_kl"]) / 2
    inr = kwh * tariff_mid + (l / 1000.0) * water_cost_mid
    return {"kwh": round(kwh, 2), "l": round(l, 2), "inr": round(inr, 2), "kind": "measured"}


def _base_semester_waste(seed: int) -> tuple:
    """A semester's base (unmitigated) waste in kWh and L, from the real history's measured
    excess (summed over incidents, not raw intervals) scaled from HISTORY_WEEKS up to
    SEMESTER_WEEKS."""
    anomalies = json.loads((OUT / "anomalies.json").read_text())
    kwh = sum(a["excess"] for a in anomalies if a["metric"] == "energy")
    l = sum(a["excess"] for a in anomalies if a["metric"] == "water")
    scale = SEMESTER_WEEKS / HISTORY_WEEKS
    return kwh * scale, l * scale


def _catch_rates() -> dict:
    """Policy -> fraction of base waste averted, from the real detector's measured performance
    (scorecard.json): no_action never catches anything; threshold_only uses the plain median
    baseline's recall (no GBR/Isolation Forest/CUSUM); ai_warden_assisted uses the full detector's."""
    scorecard = json.loads((OUT / "scorecard.json").read_text())
    full_recall = np.mean([s["recall"] for s in scorecard["scenarios"]])
    median_variant = next(v for v in scorecard["ablation"] if v["variant"] == "median_baseline")
    threshold_recall = np.mean([s["recall"] for s in median_variant["scenarios"]])
    return {"no_action": 0.0, "threshold_only": float(threshold_recall), "ai_warden_assisted": float(full_recall)}


def simulate_semesters(n: int = 1000, seed: int = 42) -> dict:
    a = _assumptions()
    rng = np.random.default_rng(seed)
    base_kwh, base_l = _base_semester_waste(seed)
    catch = _catch_rates()

    tariff = _sample(rng, a["tariff_inr_per_kwh"], n)
    water_cost = _sample(rng, a["water_cost_inr_per_kl"], n)
    # Semester-to-semester variability in how much waste actually occurs (occupancy, weather,
    # staff turnover, ...), applied identically across policies for a fair paired comparison.
    noise = rng.lognormal(mean=0.0, sigma=0.15, size=n)

    policies = []
    inr_by_policy = {}
    for policy, catch_rate in catch.items():
        kwh_waste = base_kwh * noise * (1 - catch_rate)
        l_waste = base_l * noise * (1 - catch_rate)
        inr = kwh_waste * tariff + (l_waste / 1000.0) * water_cost
        inr_by_policy[policy] = inr
        counts, edges = np.histogram(inr, bins=8)
        hist = [[round(float(edges[i]), 2), int(counts[i])] for i in range(len(counts))]
        policies.append({"policy": policy, "inr": _pct(inr), "hist": hist})

    beats = inr_by_policy["ai_warden_assisted"] < inr_by_policy["no_action"]
    p_ai_beats_status_quo = float(beats.mean())

    # contracts/fixtures/montecarlo.json's curves_sample: cumulative INR over the semester for
    # the no-mitigation and AI-assisted ends of the policy range, linear in days as a simple
    # sample curve (the real per-policy distributions are in "policies" above).
    by_policy = {p["policy"]: p["inr"]["p50"] for p in policies}
    days = SEMESTER_WEEKS * 7
    checkpoints = [0, round(days * 0.25), round(days * 0.5), round(days * 0.75), days]
    curves_sample = {
        "status_quo": [[cp, round(by_policy["no_action"] * cp / days, 2)] for cp in checkpoints],
        "ai_alerts": [[cp, round(by_policy["ai_warden_assisted"] * cp / days, 2)] for cp in checkpoints],
    }

    return {"runs": n, "policies": policies, "p_ai_beats_status_quo": round(p_ai_beats_status_quo, 4),
            "curves_sample": curves_sample}


def _assumptions_fixture() -> list:
    """Flatten config/school.yaml's assumptions ranges to contracts/fixtures/assumptions.json's
    point-value shape (key, label, value, unit, basis): value is the range's midpoint."""
    a = _assumptions()

    def mid(spec):
        return round(sum(spec) / 2, 4) if isinstance(spec, (list, tuple)) else spec

    rows = [
        {"key": "tariff", "label": "Electricity tariff", "value": mid(a["tariff_inr_per_kwh"]),
         "unit": "INR/kWh", "basis": "KERC LT-2 educational energy charge, team estimate range"},
        {"key": "water_cost", "label": "Water cost", "value": mid(a["water_cost_inr_per_kl"]),
         "unit": "INR/kL", "basis": "Bengaluru municipal water, team estimate range"},
        {"key": "emission_factor", "label": "Grid emission factor", "value": mid(a["emission_factor_kg_per_kwh"]),
         "unit": "kg CO2/kWh", "basis": "CEA CO2 Baseline Database v20"},
        {"key": "fix_rate", "label": "Fix effectiveness", "value": mid(a["fix_rate"]),
         "unit": "share", "basis": "Team assumption: share of a caught issue's waste eliminated"},
    ]
    for label, rng_ in a["duration_until_fixed_days"].items():
        rows.append({"key": f"duration_until_fixed_{label}", "label": f"Days to fix, {label}",
                     "value": mid(rng_), "unit": "days", "basis": "Team assumption"})
    for label, rng_ in a["recurrence_per_year"].items():
        rows.append({"key": f"recurrence_{label}", "label": f"Recurrence, {label}",
                     "value": mid(rng_), "unit": "times/year", "basis": "Team assumption"})
    return rows


def run() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "montecarlo.json").write_text(json.dumps(simulate_semesters(), indent=2))
    (OUT / "assumptions.json").write_text(json.dumps(_assumptions_fixture(), indent=2))
    print("montecarlo: wrote montecarlo.json and assumptions.json")


if __name__ == "__main__":
    try:
        run()
    except NotImplementedError as e:
        print(f"[todo] {e}")
