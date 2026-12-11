"""Sohan's tests for Detector v2 (GBR baseline, Isolation Forest, CUSUM, active state).

May read ground_truth here (evaluation-only); models/ itself must never read it.
"""
import json
import sqlite3

import pandas as pd

from data_engine import CONTRACTS, DB_PATH, MODELS
from data_engine.models.detector import Detector


def _readings_and_truth():
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql("select * from readings", con)
    gt = pd.read_sql("select * from ground_truth", con)
    con.close()
    return df, gt


def test_load_picks_gbr_when_files_exist():
    det = Detector.load()
    assert det.gbr_models  # non-empty: at least one metric has a GBR model file
    assert "energy" in det.gbr_models and "water" in det.gbr_models


def _fixture_keys(fx, got, path="$"):
    missing = []
    if isinstance(fx, dict):
        for k, v in fx.items():
            if k not in got:
                missing.append(f"{path}.{k}")
            else:
                missing += _fixture_keys(v, got[k], f"{path}.{k}")
    elif isinstance(fx, list) and fx and got:
        missing += _fixture_keys(fx[0], got[0], f"{path}[0]")
    return missing


def test_model_card_has_every_fixture_key():
    fixture = json.loads((CONTRACTS / "fixtures" / "model_card.json").read_text())
    card = json.loads((MODELS / "model_card.json").read_text())
    assert _fixture_keys(fixture, card) == []


def test_drift_status_has_an_entry_for_c1a():
    det = Detector.load()
    status = det.drift_status()
    assert "C1A" in status
    assert {"metric", "cusum", "alarm", "since"} <= set(status["C1A"])


def test_overflow_spike_flagged_on_first_interval():
    det = Detector.load()
    df, gt = _readings_and_truth()
    overflow = gt[gt["scenario"] == "overflow"].sort_values("ts")
    first_ts = overflow.iloc[0]["ts"]
    day = df[(df["zone_id"] == "PUMP") & (df["metric"] == "water")].sort_values("ts")
    scored = det.score_frame(day)
    first_row = scored[scored["ts"] == first_ts]
    assert bool(first_row.iloc[0]["flag"])


def test_score_frame_and_stream_agree_on_a_staff_day():
    det = Detector.load()
    df, _ = _readings_and_truth()
    day = df[(df["zone_id"] == "STAFF") & (df["metric"] == "energy") & (df["ts"] >= "2026-10-20T00:00")
             & (df["ts"] < "2026-10-21T00:00")].sort_values("ts")
    scored = det.score_frame(day)

    stream = det.stream()
    flags = [
        stream.update("STAFF", "energy", row["value"],
                       {"hour": row["hour"], "day_type": row["day_type"], "occupancy": row["occupancy"],
                        "scheduled": bool(row["scheduled"]), "outdoor_temp_c": row["outdoor_temp_c"],
                        "clock": row["ts"][-5:]})["flag"]
        for _, row in day.iterrows()
    ]
    assert list(scored["flag"]) == flags
