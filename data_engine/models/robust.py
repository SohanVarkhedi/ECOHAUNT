"""models.robust. Owner: Sohan. See the models plan doc, Methods section.

Robust (MAD-based) z-score on the baseline residual, flagged only one-sided (over-use).
Normally needs a short persistence window so single noisy intervals don't fire alerts, but a
spike (z > 3x threshold) flags immediately, with no persistence wait.
"""
import json

import pandas as pd

from .. import MODELS
from .baseline import active_col

Z_THRESHOLD = 3.5
SPIKE_MULTIPLIER = 3
SPIKE_THRESHOLD = Z_THRESHOLD * SPIKE_MULTIPLIER  # 10.5
PERSIST_ENERGY = 2
PERSIST_WATER_NIGHT = 4
PERSIST_WATER_DAY = 2


def fit(df: pd.DataFrame) -> list:
    """df: validation rows with residual = value - expected already computed, plus
    zone_id, metric, occupied, scheduled, expected. Returns one row per (zone_id, metric, active)."""
    d = df.copy()
    d["active"] = active_col(d)
    rows = []
    for (zone_id, metric, active), g in d.groupby(["zone_id", "metric", "active"]):
        median_r = float(g["residual"].median())
        mad = float((g["residual"] - median_r).abs().median())
        median_expected = float(g["expected"].median())
        floor = 0.01 if metric == "energy" else 1.0
        eps = max(mad, 0.05 * abs(median_expected), floor)
        rows.append({"zone_id": zone_id, "metric": metric, "active": int(active),
                     "median_r": median_r, "mad": mad, "median_expected": median_expected, "eps": eps})
    return rows


def save(rows: list, path=MODELS) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "robust_stats.json").write_text(json.dumps(rows))


def load(path=MODELS) -> list:
    return json.loads((path / "robust_stats.json").read_text())


def build_index(rows: list) -> dict:
    return {(r["zone_id"], r["metric"], int(r["active"])): r for r in rows}


def z_one(residual: float, stats) -> float:
    if stats is None:
        return 0.0
    return 0.6745 * (residual - stats["median_r"]) / stats["eps"]


def compute_z(df: pd.DataFrame, rows: list) -> pd.Series:
    """Vectorized form of z_one, for batch scoring."""
    stats_df = pd.DataFrame(rows)[["zone_id", "metric", "active", "median_r", "eps"]]
    d = df.copy()
    d["active"] = active_col(d)
    m = d.merge(stats_df, on=["zone_id", "metric", "active"], how="left")
    median_r = m["median_r"].fillna(0.0)
    eps = m["eps"].fillna(1.0)
    z = 0.6745 * (m["residual"] - median_r) / eps
    z.index = df.index
    return z


def persist_k(metric: str, hour: int) -> int:
    if metric == "energy":
        return PERSIST_ENERGY
    return PERSIST_WATER_NIGHT if 0 <= hour <= 4 else PERSIST_WATER_DAY
