"""models.iforest. Owner: Sohan. One Isolation Forest per metric.

Isolation Forest never raises an alert by itself -- it only upgrades a robust-z alert's
confidence from "review" to "high" once the persistence check has already flagged.

Features are per-zone scale-free (robust_z, residual and actual value divided by the zone's own
typical occupied-hours expected, hour, active, day_type): the 7 zones' magnitudes differ by orders
of magnitude (PUMP's fill litres vs WASH's), and the same multi-zone-scale problem that broke the
GBR baseline (see baseline.py) would bias one shared Isolation Forest toward the largest-scale
zone's notion of "normal" if raw units were used.
"""
import json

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
    group's median_expected from robust stats): the scale every per-zone feature is divided by."""
    return {(r["zone_id"], r["metric"]): max(float(r["median_expected"]), EPS)
            for r in robust_rows if r["active"] == 1}


def _features(df: pd.DataFrame, scale_map: dict) -> pd.DataFrame:
    scale = pd.Series([scale_map.get(k, EPS) for k in zip(df["zone_id"], df["metric"])], index=df.index)
    return pd.DataFrame({
        "robust_z": df["robust_z"].astype(float),
        "residual_scaled": df["residual"].astype(float) / scale,
        "actual_scaled": df["value"].astype(float) / scale,
        "hour": df["hour"].astype(float),
        "active": df["active"].astype(int),
        "day_type_code": df["day_type"].map(DAY_TYPE_CODE).fillna(0).astype(int),
    }, index=df.index)


def fit(df: pd.DataFrame, robust_rows: list) -> dict:
    """df: training rows (weeks 1-6) with value, expected, residual, robust_z, hour, active,
    day_type already set. One IsolationForest per metric."""
    scale_map = zone_scale_map(robust_rows)
    models = {}
    for metric in METRICS:
        sub = df[df["metric"] == metric]
        if sub.empty:
            continue
        model = IsolationForest(n_estimators=N_ESTIMATORS, contamination=CONTAMINATION,
                                 max_samples=MAX_SAMPLES, random_state=RANDOM_STATE)
        model.fit(_features(sub, scale_map))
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
    """Returns (iforest_flag, iforest_score), both aligned to df.index."""
    scale_map = zone_scale_map(robust_rows)
    flag = pd.Series(False, index=df.index)
    sc = pd.Series(0.0, index=df.index)
    for metric, model in models.items():
        mask = (df["metric"] == metric).to_numpy()
        if not mask.any():
            continue
        X = _features(df.loc[mask], scale_map)
        flag.loc[mask] = model.predict(X) == -1
        sc.loc[mask] = model.score_samples(X)
    return flag, sc


def score_one(models: dict, row: dict, robust_rows: list):
    """One-row form of score(), for the live stream. Returns (iforest_flag, iforest_score)."""
    model = models.get(row["metric"])
    if model is None:
        return False, 0.0
    scale_map = zone_scale_map(robust_rows)
    X = _features(pd.DataFrame([row]), scale_map)
    return bool(model.predict(X)[0] == -1), float(model.score_samples(X)[0])
