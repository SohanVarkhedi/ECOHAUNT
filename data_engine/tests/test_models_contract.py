"""Sohan's contract tests: shapes Siddharth depends on."""
import numpy as np
import pandas as pd

from data_engine.features import make_features
from data_engine.models.detector import Detector
from data_engine.physics import zone_reading

CTX = {"hour": 2, "day_type": "saturday", "occupancy": 0, "scheduled": False, "outdoor_temp_c": 19.0, "clock": "02:00"}
STREAM_KEYS = {"expected", "residual", "robust_z", "iforest", "flag", "new_alert", "confidence", "label"}
FRAME_COLS = {"expected", "residual", "robust_z", "z_flag", "iforest_flag", "iforest_score", "flag", "confidence", "label"}


def _rows():
    return pd.DataFrame([{"ts": "2026-11-03T02:00", "zone_id": "LAB", "metric": "energy", "value": 1.05, "occupancy": 0,
                          "occupied": 0, "scheduled": 0, "day_type": "saturday", "hour": 2, "outdoor_temp_c": 19.0}])


def test_physics_shape_and_non_negative():
    r = zone_reading([{"kw": 1.5, "flow_lpm": 0, "on": True}, {"kw": 0, "flow_lpm": 9, "on": True}], np.random.default_rng(0))
    assert set(r) == {"energy_kwh", "water_l"} and r["energy_kwh"] >= 0 and r["water_l"] >= 0


def test_detector_stream_shape():
    res = Detector.load().stream().update("LAB", "energy", 1.05, CTX)
    assert STREAM_KEYS <= set(res)


def test_detector_frame_shape():
    out = Detector.load().score_frame(_rows())
    assert FRAME_COLS <= set(out.columns)


def test_features_build():
    assert len(make_features(_rows()).columns) > 10
