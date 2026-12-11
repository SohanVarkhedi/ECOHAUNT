"""models.baseline. Owner: Sohan. See the models plan doc, Methods section.

Two baselines, same interface (predict/predict_one on "expected"):
- GBR: one HistGradientBoostingRegressor per metric on features.make_features(df), the main model.
- median: expected = median(value) over the training weeks, grouped by
  (zone_id, metric, day_class, hour, active). day_class collapses day_type into "working"
  (weekday, exam), "saturday", "closed" (sunday, holiday). active = occupied OR scheduled.
  When a group has no training rows, fall back: drop active, then drop day_class too.
  Used as the fallback when no GBR model file exists.
"""
import json

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .. import MODELS
from ..features import make_features

WORKING_DAY_TYPES = {"weekday", "exam"}
GBR_PARAMS = dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, loss="absolute_error", random_state=42,
                   early_stopping=False)  # sklearn's early_stopping="auto" default cuts max_iter=300 short here
RESIDUAL_DROP_QUANTILE = 0.99
METRICS = ["energy", "water"]
# Many training rows across zones share the exact value 0.0 (unoccupied/idle periods).
# With loss="absolute_error" the split search's gradients are coarse (sign-based), so
# exact ties among those zero rows can make the greedy histogram search pick an arbitrary,
# uninformative split and never recover (verified: a target perturbation far below this,
# e.g. 1e-9, is enough to fix it). This jitter is far below any physical measurement noise
# (physics.py's own NOISE_SD=0.08) and is applied only to the training target fed to the
# tree fit, never to predictions or to any value reported elsewhere.
TIE_BREAK_JITTER = 1e-6


def day_class(day_type: str) -> str:
    if day_type in WORKING_DAY_TYPES:
        return "working"
    if day_type == "saturday":
        return "saturday"
    return "closed"  # sunday, holiday


def active_col(df: pd.DataFrame) -> pd.Series:
    return ((df["occupied"].astype(int) == 1) | (df["scheduled"].astype(int) == 1)).astype(int)


# ---------------------------------------------------------------- median fallback

def fit(df: pd.DataFrame) -> dict:
    """df: training rows with zone_id, metric, value, occupied, scheduled, day_type, hour.
    Returns the three fallback-level median tables, each a list of records."""
    d = df.copy()
    d["day_class"] = d["day_type"].map(day_class)
    d["active"] = active_col(d)

    full = (d.groupby(["zone_id", "metric", "day_class", "hour", "active"])["value"]
            .median().reset_index().rename(columns={"value": "expected"}))
    drop_active = (d.groupby(["zone_id", "metric", "day_class", "hour"])["value"]
                   .median().reset_index().rename(columns={"value": "expected"}))
    drop_day_class = (d.groupby(["zone_id", "metric", "hour"])["value"]
                       .median().reset_index().rename(columns={"value": "expected"}))
    return {
        "full": full.to_dict(orient="records"),
        "drop_active": drop_active.to_dict(orient="records"),
        "drop_day_class": drop_day_class.to_dict(orient="records"),
    }


def save(data: dict, path=MODELS) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "baseline_median.json").write_text(json.dumps(data))


def load(path=MODELS) -> dict:
    return json.loads((path / "baseline_median.json").read_text())


def build_index(data: dict) -> dict:
    """Plain-dict lookups for the live stream (one row at a time)."""
    full = {(r["zone_id"], r["metric"], r["day_class"], r["hour"], r["active"]): r["expected"]
            for r in data["full"]}
    drop_active = {(r["zone_id"], r["metric"], r["day_class"], r["hour"]): r["expected"]
                   for r in data["drop_active"]}
    drop_day_class = {(r["zone_id"], r["metric"], r["hour"]): r["expected"]
                       for r in data["drop_day_class"]}
    return {"full": full, "drop_active": drop_active, "drop_day_class": drop_day_class}


def predict_one(index: dict, zone_id: str, metric: str, day_type: str, hour: int, active: int) -> float:
    dc = day_class(day_type)
    key = (zone_id, metric, dc, hour, int(active))
    if key in index["full"]:
        return index["full"][key]
    key2 = (zone_id, metric, dc, hour)
    if key2 in index["drop_active"]:
        return index["drop_active"][key2]
    key3 = (zone_id, metric, hour)
    return index["drop_day_class"].get(key3, 0.0)


def predict(df: pd.DataFrame, data: dict) -> pd.Series:
    """Vectorized form of predict_one, for batch scoring."""
    d = df.copy()
    d["day_class"] = d["day_type"].map(day_class)
    d["active"] = active_col(d)

    full = pd.DataFrame(data["full"])
    drop_active = pd.DataFrame(data["drop_active"]).rename(columns={"expected": "expected_da"})
    drop_day_class = pd.DataFrame(data["drop_day_class"]).rename(columns={"expected": "expected_dd"})

    m = d.merge(full, on=["zone_id", "metric", "day_class", "hour", "active"], how="left")
    m = m.merge(drop_active, on=["zone_id", "metric", "day_class", "hour"], how="left")
    m = m.merge(drop_day_class, on=["zone_id", "metric", "hour"], how="left")
    expected = m["expected"].fillna(m["expected_da"]).fillna(m["expected_dd"]).fillna(0.0)
    expected.index = df.index
    return expected


# ---------------------------------------------------------------- GBR (the main model)

def _fit_one_gbr(X: pd.DataFrame, y: np.ndarray, zone_id: pd.Series) -> HistGradientBoostingRegressor:
    rng = np.random.default_rng(GBR_PARAMS["random_state"])
    y_fit = y + rng.normal(0.0, TIE_BREAK_JITTER, size=len(y))
    model = HistGradientBoostingRegressor(**GBR_PARAMS)
    model.fit(X, y_fit)
    resid = np.abs(y - model.predict(X))
    # Relative residual, per zone: zones' value scales differ by orders of magnitude (e.g.
    # PUMP's fill litres vs WASH's), so a raw-magnitude residual cutoff, even computed per
    # zone, mostly flags a zone's own legitimate high-value rows (their absolute error is
    # bigger simply because the target is bigger) rather than true outliers.
    rel = resid / (np.abs(y) + 1.0)
    cutoff = pd.Series(rel, index=zone_id.index).groupby(zone_id).transform(
        lambda s: np.quantile(s, RESIDUAL_DROP_QUANTILE))
    keep = (rel <= cutoff.to_numpy())
    # Continue training (warm_start) on the filtered data instead of refitting from scratch:
    # with loss="absolute_error" the split search's gradients are coarse (sign-based) and
    # ties are common, so a handful of dropped rows can be enough to flip an early tie-break
    # away from the informative feature on a cold refit. Warm-starting keeps the structure
    # the first fit already found and only adds trees for the outlier-filtered data.
    model.set_params(warm_start=True, max_iter=GBR_PARAMS["max_iter"] + 50)
    model.fit(X[keep], y_fit[keep])
    return model


def fit_gbr(df: pd.DataFrame) -> dict:
    """df: training rows (weeks 1-6), all metered zones x metrics. One model per metric."""
    models = {}
    for metric in METRICS:
        sub = df[df["metric"] == metric]
        if sub.empty:
            continue
        models[metric] = _fit_one_gbr(make_features(sub), sub["value"].to_numpy(), sub["zone_id"])
    return models


def save_gbr(models: dict, path=MODELS) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for metric, model in models.items():
        joblib.dump(model, path / f"gbr_{metric}.joblib")


def load_gbr(path=MODELS) -> dict:
    models = {}
    for metric in METRICS:
        p = path / f"gbr_{metric}.joblib"
        if p.exists():
            models[metric] = joblib.load(p)
    return models


def predict_gbr(df: pd.DataFrame, models: dict) -> pd.Series:
    out = pd.Series(0.0, index=df.index, dtype=float)
    for metric, model in models.items():
        mask = (df["metric"] == metric).to_numpy()
        if not mask.any():
            continue
        pred = np.clip(model.predict(make_features(df.loc[mask])), 0.0, None)
        out.loc[mask] = pred
    return out


def predict_gbr_one(models: dict, row: dict) -> float:
    """One-row form of predict_gbr, for the live stream."""
    model = models.get(row["metric"])
    if model is None:
        return 0.0
    X = make_features(pd.DataFrame([row]))
    return float(max(0.0, model.predict(X)[0]))
