"""Feature engineering shared by training and the live Detector. Owner: Sohan.

make_features(df) -> pd.DataFrame of model inputs. Input columns: zone_id, metric, hour, day_type,
occupancy, occupied, scheduled, outdoor_temp_c (+ ts or clock). Never duplicate this in backend/.
"""
import numpy as np
import pandas as pd

ZONES = ["LAB", "C1A", "C1B", "STAFF", "AUDI", "WASH", "PUMP"]
DAY_TYPES = ["weekday", "saturday", "sunday", "holiday", "exam"]
DOW = {"weekday": 2, "saturday": 5, "sunday": 6, "holiday": 2, "exam": 2}


def _minute_of_hour(df: pd.DataFrame) -> pd.Series:
    """Minute (0-59) within the hour, from ts ("...THH:MM") or clock ("HH:MM") if present,
    else 0. hour alone can't tell a device's 15-minute schedule boundary (e.g. PUMP's
    05:30-06:30 fill) from the rest of its hour; this is why make_features takes ts/clock too."""
    if "ts" in df.columns:
        return df["ts"].str.slice(-2).astype(float)
    if "clock" in df.columns:
        return df["clock"].str.slice(-2).astype(float)
    return pd.Series(0.0, index=df.index)


def make_features(df: pd.DataFrame) -> pd.DataFrame:
    # scheduled/occupied/occupancy come first: HistGradientBoostingRegressor's greedy
    # split search breaks ties (common under absolute_error loss on sparse targets) by
    # lowest column index, so the most directly predictive features must lead or the
    # model can get stuck on an early, uninformative split.
    out = pd.DataFrame(index=df.index)
    out["scheduled"] = df["scheduled"].astype(int)
    out["occupied"] = df["occupied"].astype(int)
    out["occupancy"] = df["occupancy"].astype(float)
    for z in ZONES:
        out[f"zone_{z}"] = (df["zone_id"] == z).astype(int)
    h = df["hour"].astype(float) + _minute_of_hour(df) / 60.0
    out["hour_sin"], out["hour_cos"] = np.sin(2 * np.pi * h / 24), np.cos(2 * np.pi * h / 24)
    dow = df["day_type"].map(DOW).fillna(2).astype(float)
    out["dow_sin"], out["dow_cos"] = np.sin(2 * np.pi * dow / 7), np.cos(2 * np.pi * dow / 7)
    for d in DAY_TYPES:
        out[f"day_{d}"] = (df["day_type"] == d).astype(int)
    out["temp"] = df["outdoor_temp_c"].astype(float)
    out["cooling"] = df["occupied"].astype(int) * np.maximum(0, df["outdoor_temp_c"].astype(float) - 24)
    return out
