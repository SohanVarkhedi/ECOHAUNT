"""models.iforest. Owner: Sohan. One Isolation Forest per metric.

Isolation Forest never raises an alert by itself -- it only upgrades a robust-z alert's
confidence from "review" to "high" once the persistence check has already flagged.
"""
import json

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from .. import MODELS

N_ESTIMATORS = 200
CONTAMINATION = 0.02
RANDOM_STATE = 42
EPS = 1e-6
METRICS = ["energy", "water"]


def _features(df: pd.DataFrame) -> pd.DataFrame:
    hour = df["hour"].astype(float)
    expected = df["expected"].astype(float)
    residual = df["residual"].astype(float)
    return pd.DataFrame({
        "value": df["value"].astype(float),
        "expected": expected,
        "residual": residual,
        "residual_ratio": residual / (expected + EPS),
        "occupancy": df["occupancy"].astype(float),
        "hour_sin": np.sin(2 * np.pi * hour / 24),
        "hour_cos": np.cos(2 * np.pi * hour / 24),
        "scheduled": df["scheduled"].astype(int),
    }, index=df.index)


def fit(df: pd.DataFrame) -> dict:
    """df: training rows (weeks 1-6) with value, expected, residual, occupancy, hour, scheduled
    already set. One IsolationForest per metric."""
    models = {}
    for metric in METRICS:
        sub = df[df["metric"] == metric]
        if sub.empty:
            continue
        model = IsolationForest(n_estimators=N_ESTIMATORS, contamination=CONTAMINATION,
                                 random_state=RANDOM_STATE)
        model.fit(_features(sub))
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


def score(df: pd.DataFrame, models: dict):
    """Returns (iforest_flag, iforest_score), both aligned to df.index."""
    flag = pd.Series(False, index=df.index)
    sc = pd.Series(0.0, index=df.index)
    for metric, model in models.items():
        mask = (df["metric"] == metric).to_numpy()
        if not mask.any():
            continue
        X = _features(df.loc[mask])
        flag.loc[mask] = model.predict(X) == -1
        sc.loc[mask] = model.score_samples(X)
    return flag, sc


def score_one(models: dict, row: dict):
    """One-row form of score(), for the live stream. Returns (iforest_flag, iforest_score)."""
    model = models.get(row["metric"])
    if model is None:
        return False, 0.0
    X = _features(pd.DataFrame([row]))
    return bool(model.predict(X)[0] == -1), float(model.score_samples(X)[0])
