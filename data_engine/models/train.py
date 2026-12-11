"""make train. Owner: Sohan. Fits the GBR baseline (+ median fallback), robust z stats,
Isolation Forest, CUSUM; writes data_engine/out/models/* and model_card.json
(shape: contracts/fixtures/model_card.json)."""
import json
import sqlite3
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .. import DB_PATH, MODELS
from ..features import make_features
from ..simulate import START_DATE
from . import baseline, cusum, iforest, robust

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
    """Hourly totals of weeks 7-8 per zone x metric (using the GBR predictions already in
    valid_scored): cv_rmse, nmbe, r2, passes_g14."""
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
    train = df[df["week"].between(*TRAIN_WEEKS)].copy()

    # median fallback (used when a GBR model file is missing for a metric)
    baseline_data = baseline.fit(train)
    baseline.save(baseline_data, MODELS)

    # GBR: the main model
    gbr_models = baseline.fit_gbr(train)
    baseline.save_gbr(gbr_models, MODELS)

    # expected/residual for the whole history, from the GBR baseline
    df["expected"] = baseline.predict_gbr(df, gbr_models)
    df["residual"] = df["value"] - df["expected"]
    train = df[df["week"].between(*TRAIN_WEEKS)].copy()
    valid = df[df["week"].between(*VALID_WEEKS)].copy()

    robust_rows = robust.fit(valid)
    robust.save(robust_rows, MODELS)

    # z_flag/active for the whole history: iforest trains on them, cusum masks intervals the
    # robust z-score already flagged out of its daily sums (see cusum._daily_residuals).
    df["robust_z"] = robust.compute_z(df, robust_rows)
    df["z_flag"] = df["robust_z"] > robust.Z_THRESHOLD
    df["active"] = baseline.active_col(df)
    train = df[df["week"].between(*TRAIN_WEEKS)].copy()
    valid = df[df["week"].between(*VALID_WEEKS)].copy()

    iforest_models = iforest.fit(train, robust_rows)
    iforest.save(iforest_models, MODELS)

    cusum_stats = cusum.fit(train, df)
    cusum.save(cusum_stats, MODELS)

    per_zone = _per_zone_metrics(valid)
    features_list = list(make_features(df.iloc[:1]).columns)

    version = f"gbr-v1-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    card = {
        "version": version,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "train_weeks": list(TRAIN_WEEKS),
        "valid_weeks": list(VALID_WEEKS),
        "seed": SEED,
        "baseline": {
            "model": "HistGradientBoostingRegressor",
            "fallback": "median zone x metric x day_class x hour x active",
            "features": features_list,
            "per_zone": per_zone,
        },
        "robust_z": {"threshold": robust.Z_THRESHOLD,
                     "persist": {"energy": robust.PERSIST_ENERGY, "water_night": robust.PERSIST_WATER_NIGHT}},
        "label_definitions": {
            "phantom_load": "Unoccupied energy use under half the zone's typical occupied-hours "
                             "expected level -- a standby/leftover draw (e.g. monitors on standby "
                             "plus chargers), not equipment actually running.",
            "empty_but_powered": "Unoccupied energy use at or above half the zone's typical "
                                  "occupied-hours expected level -- equipment that would normally "
                                  "only run with people there (e.g. an AC bank), left running.",
        },
        "iforest": {"n_estimators": iforest.N_ESTIMATORS, "contamination": iforest.CONTAMINATION,
                    "mode": "novelty (trained on robust-z-clean intervals only)"},
        "cusum": {"k": cusum.K, "h": cusum.H},
    }
    MODELS.mkdir(parents=True, exist_ok=True)
    (MODELS / "model_card.json").write_text(json.dumps(card, indent=2))
    print(f"trained {version}; {len(per_zone)} zone x metric pairs")


if __name__ == "__main__":
    try:
        run()
    except NotImplementedError as e:
        print(f"[todo] {e}")
