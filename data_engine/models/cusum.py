"""models.cusum. Owner: Sohan. CUSUM on daily residual sums.

Catches slow drift (an aging AC drawing a little more each day) that the robust z-score, built
for sudden jumps, misses. One-sided (over-use), per (zone_id, metric).
"""
import json

import pandas as pd

from .. import MODELS

K = 0.5
H = 5.0


def _daily_residuals(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["date"] = pd.to_datetime(d["ts"]).dt.date
    # Intervals the robust z-score already flagged are masked out of the sum, the same way a
    # closed day's intervals are skipped: CUSUM is for the slow drift the z-score misses, not for
    # re-counting a spike or leak it already caught (that would double up on the same event and,
    # worse, can swing a day's sum enough to look like drift when it's really just that event).
    z_flag = d["z_flag"] if "z_flag" in d.columns else pd.Series(False, index=d.index)
    unmasked = d[~z_flag]
    sums = (unmasked.groupby(["zone_id", "metric", "date"])["residual"].sum()
            .rename("residual").reset_index())
    sched = (d.groupby(["zone_id", "metric", "date"])["scheduled"].sum()
             .rename("_sched_sum").reset_index())
    agg = sched.merge(sums, on=["zone_id", "metric", "date"], how="left")
    agg["residual"] = agg["residual"].fillna(0.0)
    # A day with no scheduled intervals at all (holiday, or a day this zone just isn't open)
    # has nothing to accumulate: its near-zero residual isn't "in control", it's "no signal".
    agg["closed"] = agg["_sched_sum"] == 0
    return agg.drop(columns=["_sched_sum"])


def fit(train_df: pd.DataFrame, full_df: pd.DataFrame) -> dict:
    """train_df: weeks 1-6, calibrates each group's in-control center (mean) and sigma (std) of
    its daily residual sums. full_df: the whole history, in date order -- the CUSUM runs over
    all of it, standardized against that center so a baseline that's merely biased (e.g. a
    shared model underpredicting a small zone every day, not actually drifting) doesn't register
    as permanent drift. Both need residual = value - expected and z_flag (robust z over
    threshold) already computed. Returns {"zone|metric": {"zone_id","metric","sigma","alarm",
    "since", "trace":[{"date","S","alarm"}]}}."""
    train_daily = _daily_residuals(train_df)
    full_daily = _daily_residuals(full_df)
    mu_by_group = train_daily.groupby(["zone_id", "metric"])["residual"].mean()
    sigma_by_group = train_daily.groupby(["zone_id", "metric"])["residual"].std()

    stats = {}
    for (zone_id, metric), g in full_daily.groupby(["zone_id", "metric"]):
        mu = float(mu_by_group.get((zone_id, metric), 0.0))
        sigma = float(sigma_by_group.get((zone_id, metric), 0.0)) or 1.0
        S = 0.0
        in_alarm = False
        alarm_since = None
        trace = []
        for _, row in g.sort_values("date").iterrows():
            if row["closed"]:
                # Zone closed all day: carry S forward unchanged rather than updating or
                # resetting it, so a holiday/no-schedule day neither accrues drift evidence
                # nor wipes out evidence accumulated on the days before it.
                trace.append({"date": row["date"].isoformat(), "residual_z": None, "S": round(S, 4), "alarm": in_alarm})
                continue
            d_t = (row["residual"] - mu) / sigma
            S = max(0.0, S + d_t - K)
            if S > H:
                in_alarm = True
                if alarm_since is None:
                    alarm_since = row["date"].isoformat()
                S = 0.0
            elif in_alarm and S == 0.0:
                in_alarm = False
                alarm_since = None
            trace.append({"date": row["date"].isoformat(), "residual_z": round(float(d_t), 4),
                          "S": round(S, 4), "alarm": in_alarm})
        stats[f"{zone_id}|{metric}"] = {"zone_id": zone_id, "metric": metric, "sigma": sigma,
                                         "alarm": in_alarm, "since": alarm_since, "trace": trace}
    return stats


def save(stats: dict, path=MODELS) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "cusum_stats.json").write_text(json.dumps(stats))


def load(path=MODELS) -> dict:
    return json.loads((path / "cusum_stats.json").read_text())


def alarm_dates(stats: dict) -> dict:
    """{(zone_id, metric): set of ISO date strings where the drift alarm is active}."""
    return {(s["zone_id"], s["metric"]): {t["date"] for t in s["trace"] if t["alarm"]} for s in stats.values()}


def drift_status(stats: dict) -> dict:
    """{zone_id: {"metric", "cusum", "alarm", "since"}}, one entry per zone (prefers "energy")."""
    by_zone = {}
    for s in stats.values():
        zone_id = s["zone_id"]
        cur = by_zone.get(zone_id)
        if cur is None or (s["metric"] == "energy" and cur["metric"] != "energy"):
            by_zone[zone_id] = {"metric": s["metric"],
                                 "cusum": s["trace"][-1]["S"] if s["trace"] else 0.0,
                                 "alarm": s["alarm"], "since": s["since"]}
    return by_zone
