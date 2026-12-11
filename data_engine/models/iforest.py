"""models.iforest. Owner: Sohan. One Isolation Forest per metric.

Isolation Forest never raises an alert by itself -- it only upgrades a robust-z alert's
confidence from "review" to "high" once the persistence check has already flagged.

It's a novelty detector: fit only on intervals robust z did NOT flag (normal behaviour), so it
learns what "normal" looks like independently of the z-score layer, then scores everything
against that model. robust_z and residual are deliberately excluded from its features --
training on clean rows but still handing it robust_z/residual as inputs would let it just
rediscover the same z-score boundary instead of forming an independent view (actual level
relative to the zone's own scale, time of day, occupancy) of what a reading looks like.
Features are per-zone scale-free (actual value divided by the zone's own typical occupied-hours
expected): the 7 zones' magnitudes differ by orders of magnitude (PUMP's fill litres vs WASH's),
and the same multi-zone-scale problem that broke the GBR baseline (see baseline.py) would bias
one shared Isolation Forest toward the largest-scale zone's notion of "normal" if raw units
were used.
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from .. import MODELS

N_ESTIMATORS = 200
CONTAMINATION = 0.02
MAX_SAMPLES = 1.0  # default (256) is a small, noisy subsample per tree; our data is small enough
                   # (<30k rows/metric) to give every tree the full set, which is far less sensitive
                   # to which few hundred rows a given tree happened to draw near the decision boundary
RANDOM_STATE = 42
EPS = 1e-6
METRICS = ["energy", "water"]
DAY_TYPE_CODE = {"weekday": 0, "saturday": 1, "sunday": 2, "holiday": 3, "exam": 4}


def zone_scale_map(robust_rows: list) -> dict:
    """(zone_id, metric) -> that zone's typical occupied-hours expected value (the active=1
    group's median_expected from robust stats): the scale the actual-value feature is divided by."""
    return {(r["zone_id"], r["metric"]): max(float(r["median_expected"]), EPS)
            for r in robust_rows if r["active"] == 1}


def _features(df: pd.DataFrame, scale_map: dict) -> pd.DataFrame:
    scale = pd.Series([scale_map.get(k, EPS) for k in zip(df["zone_id"], df["metric"])], index=df.index)
    angle = 2 * np.pi * df["hour"].astype(float) / 24.0
    return pd.DataFrame({
        "actual_scaled": df["value"].astype(float) / scale,
        "hour_sin": np.sin(angle),
        "hour_cos": np.cos(angle),
        "active": df["active"].astype(int),
        "occupancy": df["occupancy"].astype(float),
        "day_type_code": df["day_type"].map(DAY_TYPE_CODE).fillna(0).astype(int),
    }, index=df.index)


def fit(df: pd.DataFrame, robust_rows: list) -> dict:
    """df: training rows (weeks 1-6) with value, hour, active, occupancy, day_type, z_flag
    already set. One IsolationForest per metric, trained only on rows robust z did NOT flag
    (clean/normal behaviour), with a score threshold set at the contamination quantile of the
    model's own scores on that same clean set."""
    scale_map = zone_scale_map(robust_rows)
    models = {}
    for metric in METRICS:
        sub = df[(df["metric"] == metric) & (~df["z_flag"])]
        if sub.empty:
            continue
        model = IsolationForest(n_estimators=N_ESTIMATORS, max_samples=MAX_SAMPLES, random_state=RANDOM_STATE)
        X = _features(sub, scale_map)
        model.fit(X)
        scores = model.score_samples(X)
        model.threshold_ = float(np.quantile(scores, CONTAMINATION))
        models[metric] = model
    return models


def save(models: dict, path=MODELS) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for metric, model in models.items():
        joblib.dump(model, path / f"iforest_{metric}.joblib")


def load(path=MODELS) -> dict:
    models = {}
    for metric in METRICS:
        p = path / f"iforest_{metric}.joblib"
        if p.exists():
            models[metric] = joblib.load(p)
    return models


def score(df: pd.DataFrame, models: dict, robust_rows: list):
    """Returns (iforest_flag, iforest_score), both aligned to df.index. Flag = score below the
    model's own clean-set contamination-quantile threshold (lower score_samples = more novel)."""
    scale_map = zone_scale_map(robust_rows)
    flag = pd.Series(False, index=df.index)
    sc = pd.Series(0.0, index=df.index)
    for metric, model in models.items():
        mask = (df["metric"] == metric).to_numpy()
        if not mask.any():
            continue
        X = _features(df.loc[mask], scale_map)
        scores = model.score_samples(X)
        sc.loc[mask] = scores
        flag.loc[mask] = scores < model.threshold_
    return flag, sc


def score_one(models: dict, row: dict, robust_rows: list):
    """One-row form of score(), for the live stream. Returns (iforest_flag, iforest_score)."""
    model = models.get(row["metric"])
    if model is None:
        return False, 0.0
    scale_map = zone_scale_map(robust_rows)
    X = _features(pd.DataFrame([row]), scale_map)
    s = float(model.score_samples(X)[0])
    return bool(s < model.threshold_), s
