"""make train. Owner: Sohan. Fits baseline (median), robust z stats; writes
data_engine/out/models/* and model_card.json (shape: contracts/fixtures/model_card.json).
Isolation Forest and CUSUM are wired in a later step; marked enabled: false until then."""
import json
import sqlite3
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .. import DB_PATH, MODELS
from ..simulate import START_DATE
from . import baseline, robust

SEED = 42
TRAIN_WEEKS = (1, 6)
VALID_WEEKS = (7, 8)


def _load_readings() -> pd.DataFrame:
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql("select * from readings", con)
    con.close()
    df["ts_dt"] = pd.to_datetime(df["ts"])
    df["week"] = ((df["ts_dt"].dt.normalize() - pd.Timestamp(START_DATE)).dt.days // 7) + 1
    return df


def _per_zone_metrics(valid_scored: pd.DataFrame) -> list:
    """Hourly totals of weeks 7-8 per zone x metric: cv_rmse, nmbe, r2, passes_g14."""
    hourly = (valid_scored.assign(date=valid_scored["ts_dt"].dt.date)
              .groupby(["zone_id", "metric", "date", "hour"])
              .agg(value=("value", "sum"), expected=("expected", "sum")).reset_index())
    rows = []
    for (zone_id, metric), g in hourly.groupby(["zone_id", "metric"]):
        actual, pred = g["value"].to_numpy(), g["expected"].to_numpy()
        mean_actual = actual.mean()
        resid = actual - pred
        rmse = float(np.sqrt((resid ** 2).mean()))
        cv_rmse = rmse / mean_actual if mean_actual else 0.0
        nmbe = float(resid.mean() / mean_actual) if mean_actual else 0.0
        ss_res = float((resid ** 2).sum())
        ss_tot = float(((actual - mean_actual) ** 2).sum())
        r2 = 1 - ss_res / ss_tot if ss_tot else 0.0
        rows.append({"zone_id": zone_id, "metric": metric, "cv_rmse": round(cv_rmse, 4),
                     "nmbe": round(nmbe, 4), "r2": round(r2, 4),
                     "passes_g14": bool(abs(nmbe) <= 0.10 and cv_rmse <= 0.30)})
    return rows


def run() -> None:
    df = _load_readings()
    train = df[df["week"].between(*TRAIN_WEEKS)]
    valid = df[df["week"].between(*VALID_WEEKS)].copy()

    baseline_data = baseline.fit(train)
    baseline.save(baseline_data, MODELS)

    valid["expected"] = baseline.predict(valid, baseline_data)
    valid["residual"] = valid["value"] - valid["expected"]
    robust_rows = robust.fit(valid)
    robust.save(robust_rows, MODELS)

    per_zone = _per_zone_metrics(valid)

    version = f"median-v1-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    card = {
        "version": version,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "train_weeks": list(TRAIN_WEEKS),
        "valid_weeks": list(VALID_WEEKS),
        "seed": SEED,
        "baseline": {"model": "median", "per_zone": per_zone},
        "robust_z": {"threshold": robust.Z_THRESHOLD,
                     "persist": {"energy": robust.PERSIST_ENERGY, "water_night": robust.PERSIST_WATER_NIGHT}},
        "iforest": {"enabled": False},
        "cusum": {"enabled": False},
    }
    MODELS.mkdir(parents=True, exist_ok=True)
    (MODELS / "model_card.json").write_text(json.dumps(card, indent=2))
    print(f"trained {version}; {len(per_zone)} zone x metric pairs")


if __name__ == "__main__":
    try:
        run()
    except NotImplementedError as e:
        print(f"[todo] {e}")
