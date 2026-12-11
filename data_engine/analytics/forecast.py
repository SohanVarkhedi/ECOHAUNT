"""make forecast. Owner: Sohan. Next-24h expected kWh/L per zone x metric from the GBR
baseline, using each zone's own historical schedule/occupancy pattern for the forecasted day's
day_type, with a P10-P90 band from validation-week (weeks 7-8) residual quantiles.

Writes data_engine/out/forecast.json. Shape (for Siddharth's endpoint, e.g. GET /api/forecast):
{
  "as_of": "<last known reading's ts>",
  "horizon_hours": 24,
  "basis": "<one-line description of the method>",
  "zones": [
    {
      "zone_id": "LAB", "metric": "energy", "unit": "kWh",
      "points": [{"ts": "...", "expected": 1.23, "p10": 0.9, "p90": 1.6}, ...],  # 96 x 15-min steps
      "total": {"expected": 41.2, "p10": 30.1, "p90": 55.0}
    },
    ...  # one entry per metered zone x metric
  ]
}
"""
import json
import sqlite3

import numpy as np
import pandas as pd

from .. import DB_PATH, MODELS, OUT
from ..models import baseline
from ..models.train import VALID_WEEKS
from ..simulate import START_DATE, _day_type

STEP_MINUTES = 15
HORIZON_STEPS = 96  # 24h of 15-minute steps


def _history() -> pd.DataFrame:
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql("select * from readings", con)
    con.close()
    return df


def _typical_schedule(hist: pd.DataFrame) -> pd.DataFrame:
    """Each zone/metric's typical occupancy, scheduled-fraction and outdoor temperature at a
    given (day_type, hour, minute) -- the forecast's "schedule and occupancy for that day",
    read off the zone's own observed history rather than re-running the simulator's random
    generator (which also plants faults -- not something a forecast should assume)."""
    h = hist.assign(minute=hist["ts"].str.slice(-2).astype(int))
    g = (h.groupby(["zone_id", "metric", "day_type", "hour", "minute"])
         .agg(occupancy=("occupancy", "mean"), scheduled=("scheduled", "mean"),
              outdoor_temp_c=("outdoor_temp_c", "mean"))
         .reset_index())
    g["scheduled"] = (g["scheduled"] >= 0.5).astype(int)
    return g


def _residual_quantiles(hist: pd.DataFrame, gbr_models: dict) -> dict:
    """P10/P90 of (actual - GBR expected) per (zone_id, metric, active), from the validation
    weeks (7-8) -- the same out-of-sample split train.py uses for the robust z stats -- so the
    band reflects genuine forecast error, not the model fitting its own training residuals."""
    h = hist.copy()
    h["ts_dt"] = pd.to_datetime(h["ts"])
    h["week"] = ((h["ts_dt"].dt.normalize() - pd.Timestamp(START_DATE)).dt.days // 7) + 1
    valid = h[h["week"].between(*VALID_WEEKS)].copy()
    valid["expected"] = baseline.predict_gbr(valid, gbr_models) if gbr_models else baseline.predict(
        valid, baseline.fit(h[h["week"] < VALID_WEEKS[0]]))
    valid["residual"] = valid["value"] - valid["expected"]
    valid["active"] = baseline.active_col(valid)
    q = valid.groupby(["zone_id", "metric", "active"])["residual"].quantile([0.1, 0.9]).unstack()
    q.columns = ["p10", "p90"]
    return {(z, m, a): (float(row.p10), float(row.p90)) for (z, m, a), row in q.iterrows()}


def run() -> None:
    hist = _history()
    sched = _typical_schedule(hist)
    gbr_models = baseline.load_gbr(MODELS)
    res_q = _residual_quantiles(hist, gbr_models)

    last_ts = pd.to_datetime(hist["ts"]).max()
    start = last_ts + pd.Timedelta(minutes=STEP_MINUTES)
    pairs = sched[["zone_id", "metric"]].drop_duplicates().itertuples(index=False)

    rows = []
    for i in range(HORIZON_STEPS):
        ts = start + pd.Timedelta(minutes=STEP_MINUTES * i)
        day_type = _day_type(ts.date())
        for zone_id, metric in pairs:
            m = sched[(sched.zone_id == zone_id) & (sched.metric == metric)
                      & (sched.day_type == day_type) & (sched.hour == ts.hour) & (sched.minute == ts.minute)]
            if m.empty:
                # This (day_type, hour, minute) never occurred in the 8-week history for this
                # zone/metric (e.g. a day_type with too few examples) -- fall back to this
                # zone/metric's hour-only average across all day types.
                m = sched[(sched.zone_id == zone_id) & (sched.metric == metric) & (sched.hour == ts.hour)]
            if m.empty:
                continue
            r = m.iloc[0]
            rows.append({"zone_id": zone_id, "metric": metric, "ts": ts.strftime("%Y-%m-%dT%H:%M"),
                         "hour": ts.hour, "day_type": day_type, "occupancy": float(r.occupancy),
                         "occupied": int(r.occupancy > 0), "scheduled": int(r.scheduled),
                         "outdoor_temp_c": float(r.outdoor_temp_c)})
        pairs = sched[["zone_id", "metric"]].drop_duplicates().itertuples(index=False)

    df = pd.DataFrame(rows)
    expected = baseline.predict_gbr(df, gbr_models) if gbr_models else baseline.predict(df, baseline.fit(hist))
    df["expected"] = np.clip(expected, 0.0, None)
    df["active"] = baseline.active_col(df)

    def _band(row):
        q = res_q.get((row.zone_id, row.metric, row.active))
        if q is None:
            return row.expected, row.expected
        p10, p90 = q
        return max(0.0, row.expected + p10), max(0.0, row.expected + p90)

    band = df.apply(_band, axis=1, result_type="expand")
    df["p10"], df["p90"] = band[0], band[1]

    zones_out = []
    for (zone_id, metric), g in df.groupby(["zone_id", "metric"], sort=False):
        g = g.sort_values("ts")
        zones_out.append({
            "zone_id": zone_id, "metric": metric, "unit": "kWh" if metric == "energy" else "L",
            "points": [{"ts": r.ts, "expected": round(float(r.expected), 3),
                        "p10": round(float(r.p10), 3), "p90": round(float(r.p90), 3)}
                       for r in g.itertuples()],
            "total": {"expected": round(float(g["expected"].sum()), 2),
                      "p10": round(float(g["p10"].sum()), 2),
                      "p90": round(float(g["p90"].sum()), 2)},
        })

    doc = {
        "as_of": last_ts.strftime("%Y-%m-%dT%H:%M"),
        "horizon_hours": 24,
        "basis": ("GBR baseline (models.baseline); schedule/occupancy/outdoor_temp_c = each "
                  "zone's historical average at the forecasted day_type/hour/minute; P10-P90 "
                  "band = validation-week (weeks 7-8) residual quantiles per zone x metric x "
                  "active, added to the point forecast."),
        "zones": zones_out,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "forecast.json").write_text(json.dumps(doc, indent=2))
    print(f"forecast: {len(zones_out)} zone x metric series, {HORIZON_STEPS} steps each, as_of={doc['as_of']}")


if __name__ == "__main__":
    run()
