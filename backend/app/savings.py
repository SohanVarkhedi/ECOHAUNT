"""Observed excess (measured) vs estimated annual savings (Monte Carlo range). Owner: Siddharth."""
from __future__ import annotations

from typing import Any

import numpy as np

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


def assumptions() -> list[dict[str, Any]]:
    """Return the transparent assumption table (matches contracts/fixtures/assumptions.json)."""
    return [dict(a) for a in ASSUMPTIONS_TABLE]


def measured_inr(kwh: float = 0.0, litres: float = 0.0) -> float:
    """Convert measured electricity (kWh) and water (L) into INR using stated assumptions."""
    return round(kwh * TARIFF_INR_PER_KWH + (litres / 1000.0) * WATER_INR_PER_KL, 2)


def measured_co2_kg(kwh: float = 0.0) -> float:
    """Convert measured electricity (kWh) into kg CO2."""
    return round(kwh * CO2_KG_PER_KWH, 2)


def estimate_annual_savings(
    kwh_per_event: float,
    l_per_event: float,
    events_per_year: float,
    fix_effectiveness: tuple[float, float, float] = (0.7, 0.9, 1.0),
    tariff: tuple[float, float] = (6.75, 7.80),
    water_cost: tuple[float, float] = (40.0, 60.0),
    n: int = 2000,
    seed: int = 0,
) -> dict[str, dict[str, float]]:
    """Call Sohan's montecarlo.savings_range; fall back to local Monte Carlo until Sohan's lands."""
    try:
        from data_engine.analytics.montecarlo import savings_range

        return savings_range(
            kwh_per_event=kwh_per_event,
            l_per_event=l_per_event,
            events_per_year=events_per_year,
            fix_effectiveness=fix_effectiveness,
            tariff=tariff,
            water_cost=water_cost,
            n=n,
            seed=seed,
        )
    except NotImplementedError:
        pass

    rng = np.random.default_rng(seed)
    low, mode, high = fix_effectiveness
    eff = rng.triangular(low, mode, high, size=n)
    t_samples = rng.uniform(tariff[0], tariff[1], size=n)
    w_samples = rng.uniform(water_cost[0], water_cost[1], size=n)
    ev_samples = np.maximum(1.0, rng.normal(events_per_year, max(0.5, events_per_year * 0.15), size=n))

    kwh_arr = kwh_per_event * ev_samples * eff
    l_arr = l_per_event * ev_samples * eff
    inr_arr = kwh_arr * t_samples + (l_arr / 1000.0) * w_samples
    co2_arr = kwh_arr * CO2_KG_PER_KWH

    def _pcts(arr: np.ndarray) -> dict[str, float]:
        p10, p50, p90 = np.percentile(arr, [10, 50, 90])
        return {"p10": round(float(p10), 1), "p50": round(float(p50), 1), "p90": round(float(p90), 1)}

    return {
        "kwh": _pcts(kwh_arr),
        "l": _pcts(l_arr),
        "inr": _pcts(inr_arr),
        "co2_kg": _pcts(co2_arr),
    }
