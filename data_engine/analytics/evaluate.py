"""analytics.evaluate. Owner: Sohan. Writes data_engine/out/scorecard.json and
data_engine/out/anomalies.json (contracts/CONTRACTS.md section 6). Scores the whole history with
the trained Detector and grades it against ground_truth -- this is the one place in data_engine/
allowed to read that table; models/ never does.
"""
import json
import sqlite3

import pandas as pd

from .. import DB_PATH, MODELS, OUT
from ..models import baseline, cusum, iforest, robust
from ..models.detector import Detector
from ..models.train import TRAIN_WEEKS, VALID_WEEKS, _load_readings

SCENARIOS = ["phantom_load", "night_leak", "empty_but_powered", "overflow", "drift"]
DRIFT_TRACE_ZONE, DRIFT_TRACE_METRIC = "C1A", "energy"


def _ground_truth() -> pd.DataFrame:
    con = sqlite3.connect(DB_PATH)
    gt = pd.read_sql("select * from ground_truth", con)
    con.close()
    return gt


def _episodes(g: pd.DataFrame):
    """Split a scenario's ground_truth rows (one zone x metric x scenario) into separate
    occurrences: a gap of more than one interval (15 min) starts a new episode."""
    g = g.sort_values("ts").reset_index(drop=True)
    gap = pd.to_datetime(g["ts"]).diff() > pd.Timedelta(minutes=15)
    return g.groupby(gap.cumsum())


def _day_level_scenario(scenario: str, scored: pd.DataFrame, gt_scenario: pd.DataFrame) -> dict:
    """For a scenario the detector emits as one alert per zone x metric x day (drift), recall
    over individual 15-min intervals would be near-zero by design; grade day-by-day instead."""
    g = gt_scenario.assign(_date=gt_scenario["ts"].str.slice(0, 10))
    gt_days = pd.MultiIndex.from_frame(g[["zone_id", "metric", "_date"]].drop_duplicates())
    s = scored.assign(_date=scored["ts"].str.slice(0, 10))
    flagged = s[s["label"] == scenario]
    flagged_days = pd.MultiIndex.from_frame(flagged[["zone_id", "metric", "_date"]].drop_duplicates())
    recall = float(gt_days.isin(flagged_days).mean()) if len(gt_days) else 0.0
    precision = float(flagged_days.isin(gt_days).mean()) if len(flagged_days) else (0.0 if recall > 0 else None)
    genuine = flagged[pd.MultiIndex.from_frame(flagged[["zone_id", "metric", "_date"]]).isin(gt_days)]
    hit_rate = float(genuine["iforest_flag"].mean()) if len(genuine) else None
    return {"scenario": scenario, "precision": None if precision is None else round(precision, 4),
            "recall": round(recall, 4), "median_delay_steps": None,
            "iforest_hit_rate": None if hit_rate is None else round(hit_rate, 4)}


def _scenario_table(scored: pd.DataFrame, gt: pd.DataFrame) -> list:
    scored_key = scored.set_index(["ts", "zone_id", "metric"])
    flagged_all = scored[scored["flag"]]
    rows = []
    for scenario in SCENARIOS:
        g = gt[gt["scenario"] == scenario]
        if g.empty:
            continue
        if scenario == "drift":  # emitted one alert per zone x metric x day, not per interval
            rows.append(_day_level_scenario(scenario, scored, g))
            continue
        idx = pd.MultiIndex.from_frame(g[["ts", "zone_id", "metric"]])
        matched = scored_key.reindex(idx)
        flagged = matched["flag"].fillna(False).to_numpy()
        recall = float(flagged.mean())
        genuine = matched[matched["flag"].fillna(False)]
        hit_rate = float(genuine["iforest_flag"].mean()) if len(genuine) else None

        delays = []
        for (zone_id, metric), zm in g.groupby(["zone_id", "metric"]):
            for _, ep in _episodes(zm):
                ep_idx = pd.MultiIndex.from_frame(ep[["ts", "zone_id", "metric"]])
                ep_flagged = scored_key.reindex(ep_idx)["flag"].fillna(False).to_numpy()
                if ep_flagged.any():
                    delays.append(int(ep_flagged.argmax()))
        median_delay = int(pd.Series(delays).median()) if delays else None

        same_label = flagged_all[flagged_all["label"] == scenario]
        if len(same_label):
            same_label_idx = pd.MultiIndex.from_frame(same_label[["ts", "zone_id", "metric"]])
            gt_idx = pd.MultiIndex.from_frame(g[["ts", "zone_id", "metric"]])
            precision = float(same_label_idx.isin(gt_idx).sum() / len(same_label))
        else:
            precision = 0.0 if recall > 0 else None

        rows.append({"scenario": scenario, "precision": None if precision is None else round(precision, 4),
                     "recall": round(recall, 4), "median_delay_steps": median_delay,
                     "iforest_hit_rate": None if hit_rate is None else round(hit_rate, 4)})
    return rows


def _drift_runs(cusum_stats: dict) -> dict:
    """{(zone_id, metric): [(run_start_date, run_end_date), ...]} -- maximal consecutive-day
    CUSUM alarm runs, read straight from the trace. detector.py's drift overlay flags at most
    one interval per alarm day, and only the day's first interval still free of another label,
    so some alarm days end up with no flagged interval at all; this lets _incidents() span a
    drift incident across the whole alarm run instead of just the day(s) that happened to have
    one left to flag."""
    runs = {}
    for s in cusum_stats.values():
        dates = sorted(t["date"] for t in s["trace"] if t["alarm"])
        groups = []
        if dates:
            start = prev = dates[0]
            for d in dates[1:]:
                if (pd.Timestamp(d) - pd.Timestamp(prev)).days > 1:
                    groups.append((start, prev))
                    start = d
                prev = d
            groups.append((start, prev))
        runs[(s["zone_id"], s["metric"])] = groups
    return runs


def _drift_trace(cusum_stats: dict, zone_id: str, metric: str, pad_days: int = 3) -> dict | None:
    """The real daily CUSUM trace for one zone x metric, windowed to its alarm run plus a few
    days either side -- contracts/CONTRACTS.md's scorecard.json "drift_trace", for the website's
    CUSUM lesson step to draw instead of an illustrative bar array."""
    s = cusum_stats.get(f"{zone_id}|{metric}")
    if not s:
        return None
    trace = s["trace"]
    alarm_idx = [i for i, t in enumerate(trace) if t["alarm"]]
    if not alarm_idx:
        return None
    lo, hi = max(0, alarm_idx[0] - pad_days), min(len(trace) - 1, alarm_idx[-1] + pad_days)
    days = [{"date": t["date"], "daily_residual_z": t["residual_z"], "S": t["S"], "alarm": t["alarm"]}
            for t in trace[lo:hi + 1]]
    return {"zone_id": zone_id, "metric": metric, "k": cusum.K, "h": cusum.H, "days": days}


def _incidents(scored: pd.DataFrame, drift_runs: dict | None = None) -> list:
    """Group consecutive flagged intervals (same zone x metric x label, gap <= 1 interval, i.e.
    <= 30 min between them) into incidents: start, end, excess, label. anomalies.json lists
    these, not raw per-interval rows. drift is grouped by the CUSUM alarm run it falls in
    (drift_runs, from _drift_runs) instead of the 30-minute gap, so its start/end cover the
    whole alarm window rather than a single flagged interval."""
    flagged = scored[scored["flag"] & scored["label"].notna()].sort_values("ts").copy()
    flagged["_ts_dt"] = pd.to_datetime(flagged["ts"])
    rows = []
    for (zone_id, metric, label), g in flagged.groupby(["zone_id", "metric", "label"], sort=False):
        g = g.sort_values("_ts_dt")
        runs = drift_runs.get((zone_id, metric), []) if (label == "drift" and drift_runs) else []
        if runs:
            def _run_of(ts_dt, runs=runs):
                d = ts_dt.date().isoformat()
                for i, (rs, re) in enumerate(runs):
                    if rs <= d <= re:
                        return i
                return -1
            group_key = g["_ts_dt"].map(_run_of)
        else:
            group_key = (g["_ts_dt"].diff() > pd.Timedelta(minutes=30)).cumsum()
        for gk, ep in g.groupby(group_key):
            excess = float((ep["value"] - ep["expected"]).clip(lower=0).sum())
            if runs and gk != -1:
                rs, re = runs[gk]
                start, end = f"{rs}T00:00", f"{re}T23:45"
            else:
                start, end = ep["ts"].iat[0], ep["ts"].iat[-1]
            rows.append({
                "zone_id": zone_id, "metric": metric, "label": label,
                "start": start, "end": end, "n_intervals": len(ep),
                "actual_total": round(float(ep["value"].sum()), 4),
                "expected_total": round(float(ep["expected"].sum()), 4),
                "excess": round(excess, 4),
                "robust_z_max": round(float(ep["robust_z"].max()), 4),
                "iforest": bool(ep["iforest_flag"].any()),
                "confidence": "high" if (ep["confidence"] == "high").any() else "review",
            })
    rows.sort(key=lambda r: r["start"])
    return rows


def _false_alarms(scored: pd.DataFrame, gt: pd.DataFrame) -> pd.DataFrame:
    flagged = scored[scored["flag"]]
    gt_idx = pd.MultiIndex.from_frame(gt[["ts", "zone_id", "metric"]])
    flagged_idx = pd.MultiIndex.from_frame(flagged[["ts", "zone_id", "metric"]])
    return flagged[~flagged_idx.isin(gt_idx)]


def _genuine_high_use(scored: pd.DataFrame, gt: pd.DataFrame) -> tuple[int, int]:
    """Ground truth's "genuine" rows (simulate.py's genuine night-script events: legitimate
    high use, no fault planted) that got wrongly marked confidence "high" -- the false-positive
    rate of the Isolation Forest upgrade, not the detector's recall. (genuine_high, genuine_total)."""
    g = gt[gt["scenario"] == "genuine"]
    if g.empty:
        return 0, 0
    idx = pd.MultiIndex.from_frame(g[["ts", "zone_id", "metric"]])
    matched = scored.set_index(["ts", "zone_id", "metric"]).reindex(idx)
    return int((matched["confidence"] == "high").sum()), int(len(g))


def _fit_median_robust(valid: pd.DataFrame, baseline_data: dict) -> list:
    v = valid.copy()
    v["expected"] = baseline.predict(v, baseline_data)
    v["residual"] = v["value"] - v["expected"]
    return robust.fit(v)


def _ablation(df: pd.DataFrame, valid: pd.DataFrame, gt: pd.DataFrame, baseline_data: dict,
              gbr_models: dict, gbr_robust_rows: list, iforest_models: dict,
              full_detector: Detector) -> list:
    """median vs GBR baseline, with and without Isolation Forest and CUSUM: recall per scenario
    and the total false-alarm count, each variant scored on the whole history."""
    median_robust_rows = _fit_median_robust(valid, baseline_data)
    variants = [
        ("median_baseline", Detector("eval", baseline_data, median_robust_rows, {}, {}, None)),
        ("gbr_baseline", Detector("eval", baseline_data, gbr_robust_rows, gbr_models, {}, None)),
        ("gbr_plus_iforest", Detector("eval", baseline_data, gbr_robust_rows, gbr_models, iforest_models, None)),
        ("gbr_plus_iforest_plus_cusum", full_detector),
    ]
    out = []
    for name, det in variants:
        scored = det.score_frame(df)
        scenario_recall = []
        for scenario in SCENARIOS:
            g = gt[gt["scenario"] == scenario]
            if g.empty:
                continue
            if scenario == "drift":  # one alert per zone x metric x day, not per interval
                recall = _day_level_scenario(scenario, scored, g)["recall"]
            else:
                idx = pd.MultiIndex.from_frame(g[["ts", "zone_id", "metric"]])
                scored_key = scored.set_index(["ts", "zone_id", "metric"])
                recall = float(scored_key.reindex(idx)["flag"].fillna(False).mean())
            scenario_recall.append({"scenario": scenario, "recall": round(recall, 4)})
        false_alarms = len(_false_alarms(scored, gt))
        out.append({"variant": name, "scenarios": scenario_recall, "false_alarms": false_alarms})
    return out


def run() -> None:
    df = _load_readings()
    train = df[df["week"].between(*TRAIN_WEEKS)].copy()
    valid = df[df["week"].between(*VALID_WEEKS)].copy()
    n_weeks = int(df["week"].max())

    gt = _ground_truth()
    baseline_data = baseline.load(MODELS)
    gbr_models = baseline.load_gbr(MODELS)
    gbr_robust_rows = robust.load(MODELS)
    iforest_models = iforest.load(MODELS)

    det = Detector.load(MODELS)
    scored = det.score_frame(df)

    scenarios = _scenario_table(scored, gt)
    fa = _false_alarms(scored, gt)
    false_alarms_per_zone = fa.groupby("zone_id").size().to_dict()
    false_alarms_per_week = round(len(fa) / n_weeks, 4)

    card = json.loads((MODELS / "model_card.json").read_text())
    ablation = _ablation(df, valid, gt, baseline_data, gbr_models, gbr_robust_rows, iforest_models, det)

    gt_idx = pd.MultiIndex.from_frame(gt[["ts", "zone_id", "metric"]])
    flagged_all_rows = scored[scored["flag"]]
    confirmed = flagged_all_rows[pd.MultiIndex.from_frame(
        flagged_all_rows[["ts", "zone_id", "metric"]]).isin(gt_idx)]
    confirmed_total = int(len(confirmed))
    confirmed_high = int((confirmed["confidence"] == "high").sum())
    genuine_high, genuine_total = _genuine_high_use(scored, gt)

    cusum_path = MODELS / "cusum_stats.json"
    cusum_stats = cusum.load(MODELS) if cusum_path.exists() else {}
    drift_runs = _drift_runs(cusum_stats)
    drift_trace = _drift_trace(cusum_stats, DRIFT_TRACE_ZONE, DRIFT_TRACE_METRIC)

    scorecard = {
        "scenarios": scenarios,
        "false_alarms_per_week": false_alarms_per_week,
        "false_alarms_per_zone": false_alarms_per_zone,
        # confirmed_*: real fault alerts Isolation Forest confirmed as high confidence.
        # genuine_*: genuine (non-fault) high-use ground truth events wrongly marked high
        # confidence -- the Isolation Forest upgrade's false-positive rate, ideally 0.
        "confirmed_high": confirmed_high,
        "confirmed_total": confirmed_total,
        "genuine_high": genuine_high,
        "genuine_total": genuine_total,
        # extra keys for Siddharth's /api/results/detection (CONTRACTS.md v1.2), so this one file
        # covers both the scorecard.json and results_detection.json fixture shapes.
        "model_version": card["version"],
        "baseline_model": card["baseline"]["model"],
        "per_zone": card["baseline"]["per_zone"],  # the G14 table
        "ablation": ablation,
        "drift_trace": drift_trace,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "scorecard.json").write_text(json.dumps(scorecard, indent=2))

    explanations = {
        "phantom_load": "{zone} drew {actual} {unit} from {start} to {end} with nobody inside; expected {expected}.",
        "empty_but_powered": "{zone} drew {actual} {unit} from {start} to {end} with nobody inside, at a load close to its usual occupied-hours level; expected {expected}.",
        "night_leak": "{zone} used {actual} {unit} from {start} to {end}, expected {expected}. Sustained flow at night usually means a running fixture.",
        "overflow": "{zone} used {actual} {unit} from {start} to {end}, expected {expected}. A short spike like this usually means a stuck inlet.",
        "drift": "{zone} has been drawing more than usual on {start}; expected {expected}.",
        "unusual": "{zone} used {actual} {unit} from {start} to {end}; expected {expected}.",
    }
    incidents = _incidents(scored, drift_runs)
    anomalies = []
    for i, inc in enumerate(incidents, start=1):
        unit = "kWh" if inc["metric"] == "energy" else "L"
        text = explanations[inc["label"]].format(
            zone=inc["zone_id"], actual=round(inc["actual_total"], 2), expected=round(inc["expected_total"], 2),
            unit=unit, start=inc["start"][-5:], end=inc["end"][-5:])
        anomalies.append({
            "anomaly_id": f"A{i:04d}",
            # ts/actual/expected: backend/ (Siddharth) reads these per-anomaly, singular, so an
            # incident is represented by its start and its totals -- kept alongside start/end/
            # excess (the incident fields from CONTRACTS.md v1.3's anomalies.json) for the
            # grouping step 4b asked for, without breaking the existing per-interval contract.
            "ts": inc["start"], "actual": inc["actual_total"], "expected": inc["expected_total"],
            "robust_z": inc["robust_z_max"],
            "explanation": text, "acknowledged": False, **inc,
        })
    (OUT / "anomalies.json").write_text(json.dumps(anomalies, indent=2))

    print(f"scorecard: {len(scenarios)} scenarios, {len(fa)} false alarms; "
          f"anomalies (incidents): {len(anomalies)}")


if __name__ == "__main__":
    try:
        run()
    except NotImplementedError as e:
        print(f"[todo] {e}")
