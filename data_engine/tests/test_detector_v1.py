"""Sohan's tests for Detector v1 (median baseline + robust z + persistence + streaming).

May read ground_truth here (evaluation-only); models/ itself must never read it.
"""
import sqlite3

import pandas as pd

from data_engine import DB_PATH
from data_engine.models.detector import Detector


def _readings_and_truth():
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql("select * from readings", con)
    gt = pd.read_sql("select * from ground_truth", con)
    con.close()
    return df, gt


def test_load_after_train_is_not_stub():
    det = Detector.load()
    assert det.version != "stub"


def test_stream_update_has_contract_keys():
    det = Detector.load()
    ctx = {"hour": 2, "day_type": "saturday", "occupancy": 0, "scheduled": False,
           "outdoor_temp_c": 19.0, "clock": "02:00"}
    res = det.stream().update("LAB", "energy", 1.05, ctx)
    assert {"expected", "residual", "robust_z", "iforest", "flag", "new_alert", "confidence", "label"} <= set(res)


def test_new_alert_fires_once_over_a_flagged_run():
    det = Detector.load()
    stream = det.stream()
    ctx = {"hour": 2, "day_type": "sunday", "occupancy": 0, "scheduled": False,
           "outdoor_temp_c": 19.0, "clock": "02:00"}
    results = [stream.update("LAB", "energy", 50.0, ctx) for _ in range(5)]
    assert sum(r["new_alert"] for r in results) == 1


def test_score_frame_and_stream_agree_on_a_lab_day():
    det = Detector.load()
    df, _ = _readings_and_truth()
    day = df[(df["zone_id"] == "LAB") & (df["metric"] == "energy") & (df["ts"] >= "2026-10-16T00:00")
             & (df["ts"] < "2026-10-17T00:00")].sort_values("ts")
    scored = det.score_frame(day)

    stream = det.stream()
    flags = [
        stream.update("LAB", "energy", row["value"],
                       {"hour": row["hour"], "day_type": row["day_type"], "occupancy": row["occupancy"],
                        "scheduled": bool(row["scheduled"]), "outdoor_temp_c": row["outdoor_temp_c"],
                        "clock": f"{row['hour']:02d}:00"})["flag"]
        for _, row in day.iterrows()
    ]
    assert list(scored["flag"]) == flags


def test_s1_phantom_load_nights_are_flagged():
    det = Detector.load()
    df, gt = _readings_and_truth()
    scored = det.score_frame(df)
    merged = scored.merge(gt[gt["scenario"] == "phantom_load"], on=["ts", "zone_id", "metric"], how="inner")
    assert merged["flag"].mean() > 0.3
