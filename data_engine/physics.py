"""The one formula that turns device states into meter readings. Owner: Sohan.

Used by the history simulator AND by Siddharth's game World, so the detector sees game readings
that look exactly like its training data. Do not duplicate this logic anywhere else.
"""
import numpy as np

STEP_HOURS = 0.25      # 15-minute interval
STEP_MINUTES = 15
NOISE_SD = 0.08        # +/- 8% multiplicative noise


def zone_reading(devices: list[dict], rng: np.random.Generator) -> dict:
    """devices: [{"kw": float, "flow_lpm": float, "on": bool}] for one zone in one interval.
    Returns {"energy_kwh": float, "water_l": float}, never negative."""
    kwh = sum(d["kw"] for d in devices if d["on"]) * STEP_HOURS
    litres = sum(d["flow_lpm"] for d in devices if d["on"]) * STEP_MINUTES
    f_e = max(0.0, 1 + rng.normal(0, NOISE_SD))
    f_w = max(0.0, 1 + rng.normal(0, NOISE_SD))
    return {"energy_kwh": round(kwh * f_e, 4), "water_l": round(litres * f_w, 2)}
