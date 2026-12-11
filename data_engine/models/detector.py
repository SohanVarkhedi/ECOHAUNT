"""The Detector: the only model code that runs inside Siddharth's server. Owner: Sohan.

Interface is contract (CONTRACTS.md section 3). median baseline + robust (MAD) z-score +
persistence. Isolation Forest wiring (Step 3) will replace the confidence/label rules below;
iforest_flag/iforest_score stay False/0.0 until then.

Never reads ground_truth: that table is evaluation-only (data_engine.analytics.evaluate owns it).
"""
import json

import pandas as pd

from .. import MODELS
from . import baseline, robust

Z_THRESHOLD = robust.Z_THRESHOLD


def _label(flag, metric, occupancy, scheduled, hour, value, expected, run):
    if not flag:
        return None
    if metric == "energy":
        if occupancy == 0 and not scheduled:
            return "phantom_load"
        if occupancy == 0 and scheduled:
            return "empty_but_powered"
        return "unusual"
    # water
    if 0 <= hour <= 4 and run >= 4:
        return "night_leak"
    if expected > 0 and value > 4 * expected:
        return "overflow"
    return "unusual"


def _confidence(flag, robust_z):
    if not flag:
        return None
    return "high" if robust_z > 7 else "review"


def _process_group(sub: pd.DataFrame) -> pd.DataFrame:
    """One (zone_id, metric) group, in time order: run persistence -> flag, _run."""
    sub = sub.sort_values("ts")
    metric = sub["metric"].iat[0]
    run = 0
    flags, runs = [], []
    for z_flag, hour in zip(sub["z_flag"].tolist(), sub["hour"].tolist()):
        run = run + 1 if z_flag else 0
        k = robust.persist_k(metric, int(hour))
        flags.append(bool(z_flag) and run >= k)
        runs.append(run)
    return sub.assign(flag=flags, _run=runs)


class _Stream:
    """Stateful scorer for one live game night (persistence state per zone x metric)."""

    def __init__(self, det: "Detector"):
        self.det = det
        self.state: dict = {}  # (zone_id, metric) -> {"run": int, "flag": bool}

    def update(self, zone_id: str, metric: str, value: float, ctx: dict) -> dict:
        det = self.det
        hour, day_type = ctx["hour"], ctx["day_type"]
        occupancy, scheduled = ctx["occupancy"], ctx["scheduled"]
        occupied = int(occupancy > 0)

        if det.version == "stub":
            expected = value * 0.9
            return {"expected": round(expected, 4), "residual": round(value - expected, 4), "robust_z": 0.0,
                    "iforest": False, "flag": False, "new_alert": False, "confidence": None, "label": None}

        expected = baseline.predict_one(det.baseline_index, zone_id, metric, day_type, hour, occupied)
        residual = value - expected
        stats = det.robust_index.get((zone_id, metric, occupied))
        robust_z = robust.z_one(residual, stats)
        z_flag = robust_z > Z_THRESHOLD

        key = (zone_id, metric)
        st = self.state.setdefault(key, {"run": 0, "flag": False})
        st["run"] = st["run"] + 1 if z_flag else 0
        k = robust.persist_k(metric, hour)
        flag = bool(z_flag) and st["run"] >= k
        new_alert = flag and not st["flag"]
        st["flag"] = flag

        return {"expected": round(float(expected), 4), "residual": round(float(residual), 4),
                "robust_z": round(float(robust_z), 4), "iforest": False, "flag": flag,
                "new_alert": new_alert, "confidence": _confidence(flag, robust_z),
                "label": _label(flag, metric, occupancy, scheduled, hour, value, expected, st["run"])}


class Detector:
    def __init__(self, version: str = "stub", baseline_data=None, robust_rows=None):
        self.version = version
        self.baseline_data = baseline_data
        self.baseline_index = baseline.build_index(baseline_data) if baseline_data else None
        self.robust_rows = robust_rows
        self.robust_index = robust.build_index(robust_rows) if robust_rows else None

    @classmethod
    def load(cls, path=MODELS) -> "Detector":
        card = path / "model_card.json"
        b_path, r_path = path / "baseline_median.json", path / "robust_stats.json"
        if not (card.exists() and b_path.exists() and r_path.exists()):
            return cls("stub")
        version = json.loads(card.read_text()).get("version", "unknown")
        return cls(version, baseline.load(path), robust.load(path))

    def score_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        if self.version == "stub":
            out = df.copy()
            out["expected"] = out["value"] * 0.9
            out["residual"] = out["value"] - out["expected"]
            for c, v in [("robust_z", 0.0), ("z_flag", False), ("iforest_flag", False), ("iforest_score", 0.0),
                         ("flag", False), ("confidence", None), ("label", None)]:
                out[c] = v
            return out

        out = df.copy()
        out["expected"] = baseline.predict(out, self.baseline_data)
        out["residual"] = out["value"] - out["expected"]
        out["robust_z"] = robust.compute_z(out, self.robust_rows)
        out["z_flag"] = out["robust_z"] > Z_THRESHOLD
        out["iforest_flag"] = False
        out["iforest_score"] = 0.0

        parts = [_process_group(sub) for _, sub in out.groupby(["zone_id", "metric"], sort=False)]
        out = pd.concat(parts).sort_index()

        out["confidence"] = [_confidence(f, z) for f, z in zip(out["flag"], out["robust_z"])]
        out["label"] = [
            _label(f, m, occ, sch, h, v, e, r)
            for f, m, occ, sch, h, v, e, r in zip(
                out["flag"], out["metric"], out["occupancy"], out["scheduled"],
                out["hour"], out["value"], out["expected"], out["_run"])
        ]
        return out.drop(columns=["_run"])

    def stream(self) -> _Stream:
        return _Stream(self)
