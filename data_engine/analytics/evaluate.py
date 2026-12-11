"""analytics.evaluate. Owner: Sohan. Writes data_engine/out/scorecard.json and
data_engine/out/anomalies.json (contracts/CONTRACTS.md section 6). Scores the whole history with
the trained Detector and grades it against ground_truth -- this is the one place in data_engine/
allowed to read that table; models/ never does.
"""
import json
import sqlite3

import pandas as pd

from .. import DB_PATH, MODELS, OUT
from ..models import baseline, iforest, robust
from ..models.detector import Detector
from ..models.train import TRAIN_WEEKS, VALID_WEEKS, _load_readings

SCENARIOS = ["phantom_load", "night_leak", "empty_but_powered", "overflow", "drift"]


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


def _scenario_table(scored: pd.DataFrame, gt: pd.DataFrame) -> list:
    scored_key = scored.set_index(["ts", "zone_id", "metric"])
    flagged_all = scored[scored["flag"]]
    rows = []
    for scenario in SCENARIOS:
        g = gt[gt["scenario"] == scenario]
        if g.empty:
            continue
        idx = pd.MultiIndex.from_frame(g[["ts", "zone_id", "metric"]])
        flagged = scored_key.reindex(idx)["flag"].fillna(False).to_numpy()
        recall = float(flagged.mean())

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
                     "recall": round(recall, 4), "median_delay_steps": median_delay})
    return rows


def _false_alarms(scored: pd.DataFrame, gt: pd.DataFrame) -> pd.DataFrame:
    flagged = scored[scored["flag"]]
    gt_idx = pd.MultiIndex.from_frame(gt[["ts", "zone_id", "metric"]])
    flagged_idx = pd.MultiIndex.from_frame(flagged[["ts", "zone_id", "metric"]])
    return flagged[~flagged_idx.isin(gt_idx)]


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

    scorecard = {
        "scenarios": scenarios,
        "false_alarms_per_week": false_alarms_per_week,
        "false_alarms_per_zone": false_alarms_per_zone,
        # extra keys for Siddharth's /api/results/detection (CONTRACTS.md v1.2), so this one file
        # covers both the scorecard.json and results_detection.json fixture shapes.
        "model_version": card["version"],
        "baseline_model": card["baseline"]["model"],
        "per_zone": card["baseline"]["per_zone"],  # the G14 table
        "ablation": ablation,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "scorecard.json").write_text(json.dumps(scorecard, indent=2))

    anomalies = []
    flagged = scored[scored["flag"]].sort_values("ts")
    explanations = {
        "phantom_load": "{zone} drew {actual} {unit} at {time} with nobody inside; expected {expected}.",
        "empty_but_powered": "{zone} drew {actual} {unit} at {time} during scheduled hours with nobody inside; expected {expected}.",
        "night_leak": "{zone} used {actual} {unit} in 15 min at {time}, expected {expected}. Sustained flow at night usually means a running fixture.",
        "overflow": "{zone} used {actual} {unit} in 15 min at {time}, expected {expected}. A short spike like this usually means a stuck inlet.",
        "drift": "{zone} has been drawing a little more than usual for several days running, expected {expected}.",
        "unusual": "{zone} drew {actual} {unit} at {time}; expected {expected}.",
    }
    for i, row in enumerate(flagged.itertuples(), start=1):
        unit = "kWh" if row.metric == "energy" else "L"
        label = row.label or "unusual"
        text = explanations[label].format(
            zone=row.zone_id, actual=round(row.value, 2), expected=round(row.expected, 2),
            unit=unit, time=row.ts[-5:])
        anomalies.append({
            "anomaly_id": f"A{i:04d}", "ts": row.ts, "zone_id": row.zone_id, "metric": row.metric,
            "actual": round(float(row.value), 4), "expected": round(float(row.expected), 4),
            "robust_z": round(float(row.robust_z), 4), "iforest": bool(row.iforest_flag),
            "confidence": row.confidence, "label": label, "explanation": text, "acknowledged": False,
        })
    (OUT / "anomalies.json").write_text(json.dumps(anomalies, indent=2))

    print(f"scorecard: {len(scenarios)} scenarios, {len(fa)} false alarms; "
          f"anomalies: {len(anomalies)}")


if __name__ == "__main__":
    try:
        run()
    except NotImplementedError as e:
        print(f"[todo] {e}")
