"""The Detector: the only model code that runs inside Siddharth's server. Owner: Sohan.

Interface is contract (CONTRACTS.md section 3). GBR baseline (falls back to the median when no
GBR files exist) + robust (MAD) z-score + persistence (with an immediate spike bypass) +
Isolation Forest (upgrades confidence only) + CUSUM (drift overlay, batch-only).

Never reads ground_truth: that table is evaluation-only (data_engine.analytics.evaluate owns it).
"""
import json

import pandas as pd

from .. import MODELS
from . import baseline, cusum, iforest, robust

Z_THRESHOLD = robust.Z_THRESHOLD


def _label(flag, metric, occupancy, scheduled, hour, value, expected, run, typical_occupied):
    """typical_occupied: this zone's typical occupied-hours expected value (robust stats'
    active=1 median_expected, from the training baseline -- never ground_truth). While
    unoccupied, a load that's still at least half of that -- a device that would normally only
    run with people there, left running -- is empty_but_powered; a smaller leftover load
    (standby/phantom draw) is phantom_load."""
    if not flag:
        return None
    if metric == "energy":
        if occupancy == 0:
            if typical_occupied and value >= 0.5 * typical_occupied:
                return "empty_but_powered"
            return "phantom_load"
        return "unusual"
    # water
    if 0 <= hour <= 4 and run >= 4:
        return "night_leak"
    if expected > 0 and value > 4 * expected:
        return "overflow"
    return "unusual"


def _confidence(flag, iforest_flag):
    if not flag:
        return None
    return "high" if iforest_flag else "review"


def _typical_occupied_map(robust_rows: list) -> dict:
    """(zone_id, metric) -> active=1's median_expected (robust stats, fit on the training
    baseline's residuals) -- the "typical occupied-hours expected" _label needs."""
    return {(r["zone_id"], r["metric"]): r["median_expected"] for r in (robust_rows or []) if r["active"] == 1}


def _process_group(sub: pd.DataFrame) -> pd.DataFrame:
    """One (zone_id, metric) group, in time order: persistence (+ immediate spike bypass)
    -> flag, _run."""
    sub = sub.sort_values("ts")
    metric = sub["metric"].iat[0]
    run = 0
    flags, runs = [], []
    for z_flag, hour, z in zip(sub["z_flag"].tolist(), sub["hour"].tolist(), sub["robust_z"].tolist()):
        run = run + 1 if z_flag else 0
        k = robust.persist_k(metric, int(hour))
        spike = z > robust.SPIKE_THRESHOLD
        flags.append(bool(z_flag) and (run >= k or spike))
        runs.append(run)
    return sub.assign(flag=flags, _run=runs)


class _Stream:
    """Stateful scorer for one live game night (persistence state per zone x metric).
    CUSUM is batch-only: it doesn't need to fire within a single game night."""

    def __init__(self, det: "Detector"):
        self.det = det
        self.state: dict = {}  # (zone_id, metric) -> {"run": int, "flag": bool}

    def update(self, zone_id: str, metric: str, value: float, ctx: dict, expected_override: float | None = None) -> dict:
        """expected_override: skip the GBR/median baseline call and use this value instead.
        The baseline's prediction depends only on (zone, metric, day_type, hour, occupancy,
        scheduled, outdoor_temp_c) -- never on anything a player/warden does -- so a caller
        replaying many steps up front (analytics.rl_agent) can batch-predict a whole night's
        expected values once instead of one slow single-row model call per step."""
        det = self.det
        hour, day_type = ctx["hour"], ctx["day_type"]
        occupancy, scheduled = ctx["occupancy"], ctx["scheduled"]
        occupied = int(occupancy > 0)
        active = int(occupied or bool(scheduled))

        if det.version == "stub":
            expected = value * 0.9
            return {"expected": round(expected, 4), "residual": round(value - expected, 4), "robust_z": 0.0,
                    "iforest": False, "flag": False, "new_alert": False, "confidence": None, "label": None}

        if expected_override is not None:
            expected = expected_override
        else:
            row = {"zone_id": zone_id, "metric": metric, "hour": hour, "day_type": day_type,
                   "occupancy": occupancy, "occupied": occupied, "scheduled": int(bool(scheduled)),
                   "outdoor_temp_c": ctx["outdoor_temp_c"], "clock": ctx.get("clock", f"{hour:02d}:00")}
            if metric in det.gbr_models:
                expected = baseline.predict_gbr_one(det.gbr_models, row)
            else:
                expected = baseline.predict_one(det.baseline_index, zone_id, metric, day_type, hour, active)
        residual = value - expected
        stats = det.robust_index.get((zone_id, metric, active))
        robust_z = robust.z_one(residual, stats)
        z_flag = robust_z > Z_THRESHOLD
        spike = robust_z > robust.SPIKE_THRESHOLD

        key = (zone_id, metric)
        st = self.state.setdefault(key, {"run": 0, "flag": False})
        st["run"] = st["run"] + 1 if z_flag else 0
        k = robust.persist_k(metric, hour)
        flag = bool(z_flag) and (st["run"] >= k or spike)
        new_alert = flag and not st["flag"]
        st["flag"] = flag

        iforest_flag = False
        if flag and metric in det.iforest_models:
            iforest_row = {"zone_id": zone_id, "metric": metric, "value": value, "hour": hour,
                            "active": active, "occupancy": occupancy, "day_type": day_type}
            iforest_flag, _score = iforest.score_one(det.iforest_models, iforest_row, det.robust_rows)

        typical_occupied = det.typical_occupied.get((zone_id, metric))
        return {"expected": round(float(expected), 4), "residual": round(float(residual), 4),
                "robust_z": round(float(robust_z), 4), "iforest": iforest_flag, "flag": flag,
                "new_alert": new_alert, "confidence": _confidence(flag, iforest_flag),
                "label": _label(flag, metric, occupancy, scheduled, hour, value, expected, st["run"],
                                 typical_occupied)}


class Detector:
    def __init__(self, version: str = "stub", baseline_data=None, robust_rows=None,
                 gbr_models=None, iforest_models=None, cusum_stats=None):
        self.version = version
        self.baseline_data = baseline_data
        self.baseline_index = baseline.build_index(baseline_data) if baseline_data else None
        self.robust_rows = robust_rows
        self.robust_index = robust.build_index(robust_rows) if robust_rows else None
        self.gbr_models = gbr_models or {}
        self.iforest_models = iforest_models or {}
        self.cusum_stats = cusum_stats
        self.typical_occupied = _typical_occupied_map(robust_rows)

    @classmethod
    def load(cls, path=MODELS) -> "Detector":
        card = path / "model_card.json"
        b_path, r_path = path / "baseline_median.json", path / "robust_stats.json"
        if not (card.exists() and b_path.exists() and r_path.exists()):
            return cls("stub")
        version = json.loads(card.read_text()).get("version", "unknown")
        gbr_models = baseline.load_gbr(path)
        iforest_models = iforest.load(path)
        cusum_path = path / "cusum_stats.json"
        cusum_stats = cusum.load(path) if cusum_path.exists() else None
        return cls(version, baseline.load(path), robust.load(path), gbr_models, iforest_models, cusum_stats)

    def drift_status(self) -> dict:
        """{zone_id: {"metric", "cusum", "alarm", "since"}}. Extra method: nothing else changes."""
        if self.cusum_stats is None:
            return {}
        return cusum.drift_status(self.cusum_stats)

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
        if self.gbr_models:
            expected = baseline.predict_gbr(out, self.gbr_models)
            missing = [m for m in out["metric"].unique() if m not in self.gbr_models]
            if missing:
                med = baseline.predict(out, self.baseline_data)
                mask = out["metric"].isin(missing)
                expected.loc[mask] = med.loc[mask]
        else:
            expected = baseline.predict(out, self.baseline_data)
        out["expected"] = expected
        out["residual"] = out["value"] - out["expected"]
        out["robust_z"] = robust.compute_z(out, self.robust_rows)
        out["z_flag"] = out["robust_z"] > Z_THRESHOLD
        out["active"] = baseline.active_col(out)

        parts = [_process_group(sub) for _, sub in out.groupby(["zone_id", "metric"], sort=False)]
        out = pd.concat(parts).sort_index()

        if self.iforest_models:
            iforest_flag, iforest_score = iforest.score(out, self.iforest_models, self.robust_rows)
        else:
            iforest_flag = pd.Series(False, index=out.index)
            iforest_score = pd.Series(0.0, index=out.index)
        out["iforest_flag"] = iforest_flag
        out["iforest_score"] = iforest_score
        out.loc[~out["flag"], "iforest_flag"] = False  # iforest never raises an alert by itself

        out["confidence"] = [_confidence(f, i) for f, i in zip(out["flag"], out["iforest_flag"])]
        out["label"] = [
            _label(f, m, occ, sch, h, v, e, r, self.typical_occupied.get((z, m)))
            for f, m, occ, sch, h, v, e, r, z in zip(
                out["flag"], out["metric"], out["occupancy"], out["scheduled"],
                out["hour"], out["value"], out["expected"], out["_run"], out["zone_id"])
        ]

        if self.cusum_stats is not None:
            out = self._apply_drift_overlay(out)

        return out.drop(columns=["_run", "active"])

    def _apply_drift_overlay(self, out: pd.DataFrame) -> pd.DataFrame:
        alarm_map = cusum.alarm_dates(self.cusum_stats)
        rows = [{"zone_id": z, "metric": m, "_date": dt} for (z, m), dates in alarm_map.items() for dt in dates]
        if not rows:
            return out
        alarm_df = pd.DataFrame(rows).assign(_in_alarm=True)
        out = out.copy()
        out["_date"] = out["ts"].str.slice(0, 10)
        out = out.merge(alarm_df, on=["zone_id", "metric", "_date"], how="left")
        out["_in_alarm"] = out["_in_alarm"].eq(True)  # NaN (no alarm row merged) compares False

        # "residual > 0": a biased baseline makes its typical residual for a group ("median_r",
        # the same center the robust z-score uses) itself far from 0, so every active reading
        # would otherwise look nominally positive. Read "> 0" as above that group's own normal
        # level -- a reading excess beyond its usual bias, not just a biased baseline's noise.
        stats_df = pd.DataFrame(self.robust_rows)[["zone_id", "metric", "active", "median_r"]]
        out = out.merge(stats_df, on=["zone_id", "metric", "active"], how="left", suffixes=("", "_stat"))
        out["median_r"] = out["median_r"].fillna(0.0)

        eligible = (out["_in_alarm"] & out["label"].isna() & (out["residual"] > out["median_r"])
                    & (out["active"] == 1))
        # One alert per zone x metric x day, not one per active interval: pick the day's earliest
        # eligible interval as that day's single drift incident.
        first_per_day = (out[eligible].sort_values("ts")
                          .groupby(["zone_id", "metric", "_date"]).head(1).index)
        drift_mask = out.index.isin(first_per_day)
        out.loc[drift_mask, "flag"] = True
        out.loc[drift_mask, "label"] = "drift"
        out.loc[drift_mask, "confidence"] = "review"
        return out.drop(columns=["_date", "_in_alarm", "median_r"])

    def stream(self) -> _Stream:
        return _Stream(self)
