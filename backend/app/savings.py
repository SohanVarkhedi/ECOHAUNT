"""Observed excess (measured) vs estimated annual savings (Monte Carlo range). Owner: Siddharth."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import OUT
from .game.rules import CO2_KG_PER_KWH, TARIFF_INR_PER_KWH, WATER_INR_PER_KL

ASSUMPTIONS_TABLE: list[dict[str, Any]] = [
    {
        "key": "tariff",
        "label": "Electricity tariff",
        "value": TARIFF_INR_PER_KWH,
        "unit": "INR/kWh",
        "basis": "KERC LT-2 educational energy charge 6.75 + 0.56 true-up from May 2026; check against the school's bill",
    },
    {
        "key": "water_cost",
        "label": "Water cost",
        "value": WATER_INR_PER_KL,
        "unit": "INR/kL",
        "basis": "Placeholder; treating 1 kL in Bengaluru costs about 40",
    },
    {
        "key": "emission_factor",
        "label": "Grid emission factor",
        "value": CO2_KG_PER_KWH,
        "unit": "kg CO2/kWh",
        "basis": "CEA CO2 Baseline Database v20",
    },
    {
        "key": "recurrence_phantom",
        "label": "Phantom load recurrence",
        "value": 0.25,
        "unit": "share of weekends",
        "basis": "Team assumption",
    },
    {
        "key": "recurrence_leak",
        "label": "Night leak recurrence",
        "value": 0.15,
        "unit": "share of weeks",
        "basis": "Team assumption",
    },
    {
        "key": "fix_effectiveness_schedule",
        "label": "Fix effectiveness, schedules",
        "value": 0.9,
        "unit": "share",
        "basis": "Team assumption",
    },
    {
        "key": "fix_effectiveness_maintenance",
        "label": "Fix effectiveness, maintenance",
        "value": 0.95,
        "unit": "share",
        "basis": "Team assumption",
    },
]

_ZERO_PCT: dict[str, float] = {"p10": 0.0, "p50": 0.0, "p90": 0.0}


def assumptions(out_dir: Path | None = None) -> list[dict[str, Any]]:
    """Return assumptions from data_engine/out/assumptions.json if present, else fallback table."""
    p = (out_dir or OUT) / "assumptions.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return [dict(a) for a in ASSUMPTIONS_TABLE]


def measured_inr(kwh: float = 0.0, litres: float = 0.0) -> float:
    """Convert measured electricity (kWh) and water (L) into INR using stated assumptions."""
    return round(kwh * TARIFF_INR_PER_KWH + (litres / 1000.0) * WATER_INR_PER_KL, 2)


def measured_co2_kg(kwh: float = 0.0) -> float:
    """Convert measured electricity (kWh) into kg CO2."""
    return round(kwh * CO2_KG_PER_KWH, 2)


def _co2_pcts(kwh_pcts: dict[str, float]) -> dict[str, float]:
    return {
        k: round(float(kwh_pcts[k]) * CO2_KG_PER_KWH, 2)
        for k in ("p10", "p50", "p90")
    }


def estimate_annual_savings(
    kwh_per_event: float = 0.0,
    l_per_event: float = 0.0,
    label: str = "unusual",
    n: int = 10000,
    seed: int = 42,
) -> dict[str, Any]:
    """Delegate to Sohan's data_engine.analytics.montecarlo.savings_range(anomaly, n, seed)."""
    kwh_val = max(0.0, float(kwh_per_event))
    l_val = max(0.0, float(l_per_event))
    if kwh_val <= 0.0 and l_val <= 0.0:
        return {
            "kwh": dict(_ZERO_PCT),
            "l": dict(_ZERO_PCT),
            "inr": dict(_ZERO_PCT),
            "co2_kg": dict(_ZERO_PCT),
            "kind": "estimated",
        }

    from data_engine.analytics.montecarlo import savings_range

    kwh_pct = dict(_ZERO_PCT)
    l_pct = dict(_ZERO_PCT)
    inr_pct = dict(_ZERO_PCT)

    if kwh_val > 0.0:
        res_e = savings_range(
            {"metric": "energy", "actual": kwh_val, "expected": 0.0, "label": label},
            n=n,
            seed=seed,
        )
        kwh_pct = res_e["kwh"]
        for k in ("p10", "p50", "p90"):
            inr_pct[k] = round(inr_pct[k] + float(res_e["inr"][k]), 2)

    if l_val > 0.0:
        res_w = savings_range(
            {"metric": "water", "actual": l_val, "expected": 0.0, "label": label},
            n=n,
            seed=seed,
        )
        l_pct = res_w["l"]
        for k in ("p10", "p50", "p90"):
            inr_pct[k] = round(inr_pct[k] + float(res_w["inr"][k]), 2)

    return {
        "kwh": kwh_pct,
        "l": l_pct,
        "inr": inr_pct,
        "co2_kg": _co2_pcts(kwh_pct),
        "kind": "estimated",
    }
