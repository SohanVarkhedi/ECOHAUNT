"""Feature engineering shared by training and the live Detector. Owner: Sohan.

make_features(df) -> pd.DataFrame of model inputs. Input columns: zone_id, metric, hour, day_type,
occupancy, occupied, scheduled, outdoor_temp_c (+ ts or clock). Never duplicate this in backend/.
"""
import numpy as np
import pandas as pd

ZONES = ["LAB", "C1A", "C1B", "STAFF", "AUDI", "WASH", "PUMP"]
DAY_TYPES = ["weekday", "saturday", "sunday", "holiday", "exam"]
DOW = {"weekday": 2, "saturday": 5, "sunday": 6, "holiday": 2, "exam": 2}


def make_features(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for z in ZONES:
        out[f"zone_{z}"] = (df["zone_id"] == z).astype(int)
    h = df["hour"].astype(float)
    out["hour_sin"], out["hour_cos"] = np.sin(2 * np.pi * h / 24), np.cos(2 * np.pi * h / 24)
    dow = df["day_type"].map(DOW).fillna(2).astype(float)
    out["dow_sin"], out["dow_cos"] = np.sin(2 * np.pi * dow / 7), np.cos(2 * np.pi * dow / 7)
    for d in DAY_TYPES:
        out[f"day_{d}"] = (df["day_type"] == d).astype(int)
    out["occupancy"] = df["occupancy"].astype(float)
    out["occupied"] = df["occupied"].astype(int)
    out["scheduled"] = df["scheduled"].astype(int)
    out["temp"] = df["outdoor_temp_c"].astype(float)
    out["cooling"] = df["occupied"].astype(int) * np.maximum(0, df["outdoor_temp_c"].astype(float) - 24)
    return out
