"""The Detector: the only model code that runs inside Siddharth's server. Owner: Sohan.

Interface is contract (CONTRACTS.md section 3). This STUB returns correctly shaped values so
Siddharth can wire sessions from hour 1. Replace internals; never change the signatures.
"""
import json

import pandas as pd

from .. import MODELS


class _Stream:
    """Stateful scorer for one live game night (persistence + CUSUM state per zone x metric)."""

    def __init__(self, det: "Detector"):
        self.det = det
        self.state: dict = {}

    def update(self, zone_id: str, metric: str, value: float, ctx: dict) -> dict:
        # STUB: replace with baseline + robust z + Isolation Forest + persistence.
        expected = value * 0.9
        return {"expected": round(expected, 4), "residual": round(value - expected, 4), "robust_z": 0.0,
                "iforest": False, "flag": False, "new_alert": False, "confidence": None, "label": None}


class Detector:
    def __init__(self, version: str = "stub"):
        self.version = version

    @classmethod
    def load(cls, path=MODELS) -> "Detector":
        card = path / "model_card.json"
        version = json.loads(card.read_text()).get("version", "unknown") if card.exists() else "stub"
        return cls(version)

    def score_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out["expected"] = out["value"] * 0.9
        out["residual"] = out["value"] - out["expected"]
        for c, v in [("robust_z", 0.0), ("z_flag", False), ("iforest_flag", False), ("iforest_score", 0.0),
                     ("flag", False), ("confidence", None), ("label", None)]:
            out[c] = v
        return out

    def stream(self) -> _Stream:
        return _Stream(self)
