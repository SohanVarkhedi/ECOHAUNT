"""Recommendation templates per label x zone and explanation builder. Owner: Siddharth.

Output shape: contracts/fixtures/recommendations.json.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from . import db
from .config import DB_PATH, OUT
from .savings import estimate_annual_savings, measured_inr

ZONE_NAMES: dict[str, str] = {
    "LAB": "Computer lab",
    "C1A": "Classroom 1A",
    "C1B": "Classroom 1B",
    "STAFF": "Staffroom",
    "AUDI": "Auditorium",
    "WASH": "Washrooms",
    "PUMP": "Pump room",
    "CABIN": "Security cabin",
}

# (zone_id, label) -> (title, detail, events_per_year, fix_effectiveness, assumptions)
TEMPLATES: dict[tuple[str, str], dict[str, Any]] = {
    ("LAB", "phantom_load"): {
        "title": "Auto-shutdown PCs at 18:30 and put the 4 ACs on a timer",
        "detail": (
            "Set the OS power policy to shut down lab PCs at 18:30. Fit a timer or occupancy relay "
            "on the AC circuit, and add a Friday lock-up check by the lab assistant."
        ),
        "events_per_year": 18,
        "fix_effectiveness": (0.75, 0.90, 1.0),
        "assumptions": ["tariff", "recurrence_phantom", "fix_effectiveness_schedule", "emission_factor"],
    },
    ("C1A", "phantom_load"): {
        "title": "Fit occupancy timer on Classroom 1A lights, fans, and AC",
        "detail": (
            "Add a 'last out switches off' checklist by the door and wire an auto-off timer "
            "for after 17:00 on the AC breaker."
        ),
        "events_per_year": 26,
        "fix_effectiveness": (0.70, 0.90, 1.0),
        "assumptions": ["tariff", "recurrence_phantom", "fix_effectiveness_schedule", "emission_factor"],
    },
    ("C1A", "drift"): {
        "title": "Service Classroom 1A old AC (filters, coils, and refrigerant)",
        "detail": (
            "Power draw has climbed steadily compared to baseline. Schedule preventive HVAC "
            "maintenance to clean clogged filters and inspect the compressor."
        ),
        "events_per_year": 40,
        "fix_effectiveness": (0.70, 0.85, 0.95),
        "assumptions": ["tariff", "fix_effectiveness_maintenance", "emission_factor"],
    },
    ("C1B", "phantom_load"): {
        "title": "Add last-out switch-off checklist and occupancy sensor in Classroom 1B",
        "detail": (
            "Add a 'last out switches off' checklist for Classroom 1B and an occupancy sensor "
            "for the tube lights, fans, and smart board."
        ),
        "events_per_year": 30,
        "fix_effectiveness": (0.75, 0.90, 1.0),
        "assumptions": ["tariff", "recurrence_phantom", "fix_effectiveness_schedule", "emission_factor"],
    },
    ("C1B", "empty_but_powered"): {
        "title": "Add last-out switch-off checklist and occupancy sensor in Classroom 1B",
        "detail": (
            "Classroom 1B lights and ceiling fans were left running at near-normal load with nobody inside. "
            "Add a 'last out switches off' checklist and an occupancy sensor on the lighting and fan circuit."
        ),
        "events_per_year": 30,
        "fix_effectiveness": (0.75, 0.90, 1.0),
        "assumptions": ["tariff", "recurrence_empty_but_powered", "fix_effectiveness_schedule", "emission_factor"],
    },
    ("STAFF", "phantom_load"): {
        "title": "Put staffroom AC and water cooler on an after-hours timer",
        "detail": (
            "Keep the fridge on its dedicated 24x7 socket, and put the staffroom AC, lights, "
            "and water cooler on a 18:00 auto-off timer."
        ),
        "events_per_year": 24,
        "fix_effectiveness": (0.75, 0.90, 1.0),
        "assumptions": ["tariff", "recurrence_phantom", "fix_effectiveness_schedule", "emission_factor"],
    },
    ("AUDI", "empty_but_powered"): {
        "title": "Link auditorium AC bank and stage lights to the booking handover checklist",
        "detail": (
            "Require the event coordinator to sign off AC and stage-light shutdown on the "
            "auditorium booking sheet, backed by a 30-minute unoccupied auto-cutout."
        ),
        "events_per_year": 20,
        "fix_effectiveness": (0.75, 0.90, 1.0),
        "assumptions": ["tariff", "recurrence_phantom", "fix_effectiveness_schedule", "emission_factor"],
    },
    ("AUDI", "phantom_load"): {
        "title": "Install master contactor shutoff for auditorium after-hours",
        "detail": (
            "Wire the auditorium AC bank, stage lights, and sound system to a single master "
            "contactor that trips off automatically at 22:00 unless overridden."
        ),
        "events_per_year": 16,
        "fix_effectiveness": (0.75, 0.90, 1.0),
        "assumptions": ["tariff", "recurrence_phantom", "fix_effectiveness_schedule", "emission_factor"],
    },
    ("WASH", "night_leak"): {
        "title": "Replace leaking washroom cistern float valve and inspect basin taps",
        "detail": (
            "Log a plumbing work order to replace the worn cistern flapper/float valve causing "
            "continuous overnight flow, and add an overnight isolation check."
        ),
        "events_per_year": 20,
        "fix_effectiveness": (0.80, 0.95, 1.0),
        "assumptions": ["water_cost", "recurrence_leak", "fix_effectiveness_maintenance"],
    },
    ("WASH", "phantom_load"): {
        "title": "Put the washroom geyser on a morning-only timer",
        "detail": (
            "Install a programmable timer on the 2 kW geyser so it powers down automatically "
            "after peak washroom hours."
        ),
        "events_per_year": 25,
        "fix_effectiveness": (0.75, 0.90, 1.0),
        "assumptions": ["tariff", "recurrence_phantom", "fix_effectiveness_schedule", "emission_factor"],
    },
    ("PUMP", "overflow"): {
        "title": "Install an automatic overhead-tank float cutoff on the pump motor",
        "detail": (
            "Replace manual pump shutoff with a float-switch controller and high-level alarm "
            "so the 3.7 kW motor stops immediately when the tank is full."
        ),
        "events_per_year": 24,
        "fix_effectiveness": (0.85, 0.95, 1.0),
        "assumptions": ["tariff", "water_cost", "fix_effectiveness_maintenance", "emission_factor"],
    },
    ("PUMP", "night_leak"): {
        "title": "Inspect pump-room check valve and tank inlet line",
        "detail": (
            "Continuous water draw outside the 05:30-06:30 fill window indicates a stuck inlet "
            "valve or leaking header pipe; schedule maintenance inspection."
        ),
        "events_per_year": 16,
        "fix_effectiveness": (0.80, 0.95, 1.0),
        "assumptions": ["water_cost", "recurrence_leak", "fix_effectiveness_maintenance"],
    },
}


def _template_for(zone_id: str, label: str) -> dict[str, Any]:
    if (zone_id, label) in TEMPLATES:
        return TEMPLATES[(zone_id, label)]
    zname = ZONE_NAMES.get(zone_id, zone_id)
    if label in ("night_leak", "overflow"):
        return {
            "title": f"Inspect {zname} plumbing and valves for {label.replace('_', ' ')}",
            "detail": f"Log a maintenance ticket to inspect {zname} valves, cisterns, and inlet lines.",
            "events_per_year": 18,
            "fix_effectiveness": (0.80, 0.95, 1.0),
            "assumptions": ["water_cost", "recurrence_leak", "fix_effectiveness_maintenance"],
        }
    if label == "drift":
        return {
            "title": f"Schedule preventive maintenance for {zname} equipment",
            "detail": f"Gradual rise in baseline draw in {zname}. Clean filters and check motor/AC efficiency.",
            "events_per_year": 30,
            "fix_effectiveness": (0.70, 0.85, 0.95),
            "assumptions": ["tariff", "fix_effectiveness_maintenance", "emission_factor"],
        }
    return {
        "title": f"Add after-hours shutoff timer and checklist in {zname}",
        "detail": f"Switch off idle loads in {zname} after scheduled hours and fit an auto-off timer.",
        "events_per_year": 24,
        "fix_effectiveness": (0.75, 0.90, 1.0),
        "assumptions": ["tariff", "recurrence_phantom", "fix_effectiveness_schedule", "emission_factor"],
    }


def explanation_for(
    zone_id: str,
    metric: str,
    actual: float,
    expected: float,
    label: str | None,
    clock_or_ts: str,
    occupied: bool = False,
    scheduled: bool = False,
) -> str:
    """Build concise, plain-English explanation text for alerts and /api/anomalies."""
    zname = ZONE_NAMES.get(zone_id, zone_id)
    unit = "kWh" if metric == "energy" else "L"
    clock = clock_or_ts[-5:] if len(clock_or_ts) >= 5 else clock_or_ts
    a_fmt = f"{actual:.2f}" if metric == "energy" else f"{actual:.0f}"
    e_fmt = f"{expected:.2f}" if metric == "energy" else f"{expected:.0f}"

    if label == "night_leak":
        return (
            f"{zname}: {a_fmt} {unit} in 15 min at {clock}, expected {e_fmt}. "
            "Sustained overnight water flow usually means a running cistern or open tap."
        )
    if label == "overflow":
        return (
            f"{zname}: {a_fmt} {unit} in 15 min at {clock}, expected {e_fmt}. "
            "Sharp water spike indicates a tank overflow or pump running past fill."
        )
    if label == "drift":
        return (
            f"{zname}: {a_fmt} {unit} in 15 min at {clock}, expected {e_fmt}. "
            "Sustained upward drift suggests equipment degradation needing maintenance."
        )
    if label == "empty_but_powered":
        return (
            f"{zname}: {a_fmt} {unit} in 15 min at {clock}, expected {e_fmt}. "
            "Zone is empty, but lights or equipment are still running at near-normal load."
        )
    if not occupied and not scheduled:
        return (
            f"{zname}: {a_fmt} {unit} in 15 min, expected {e_fmt}. "
            "Nobody inside, no class scheduled."
        )
    return f"{zname}: {a_fmt} {unit} in 15 min at {clock}, expected {e_fmt} (unusual usage)."


def outcome_recommendation(
    zone_id: str,
    scenario: str,
    kwh_per_event: float,
    l_per_event: float,
    seed: int = 0,
) -> dict[str, Any]:
    """Build the recommendation object embedded in ws_outcome.json."""
    tpl = _template_for(zone_id, scenario)
    eff_kwh = max(0.0, float(kwh_per_event))
    eff_l = max(0.0, float(l_per_event))
    if eff_kwh <= 0.0 and eff_l <= 0.0:
        return {
            "text": tpl["detail"],
            "estimated_annual_inr": {"p10": 0, "p50": 0, "p90": 0},
        }
    est = estimate_annual_savings(
        kwh_per_event=eff_kwh,
        l_per_event=eff_l,
        label=scenario,
        seed=seed,
    )
    return {
        "text": tpl["detail"],
        "estimated_annual_inr": {
            "p10": round(est["inr"]["p10"]),
            "p50": round(est["inr"]["p50"]),
            "p90": round(est["inr"]["p90"]),
        },
    }


def _count_occurrences(items_sorted: list[dict[str, Any]], gap_minutes: float = 30.0) -> int:
    """Count distinct incident occurrences separated by more than `gap_minutes`."""
    if not items_sorted:
        return 1
    episodes = 1
    prev_end: datetime | None = None
    for row in items_sorted:
        start_s = str(row.get("start") or row.get("ts") or "")
        end_s = str(row.get("end") or start_s)
        try:
            cur_start = datetime.fromisoformat(start_s)
            cur_end = datetime.fromisoformat(end_s)
        except ValueError:
            continue
        if prev_end is not None and (cur_start - prev_end).total_seconds() > gap_minutes * 60.0:
            episodes += 1
        prev_end = max(prev_end, cur_end) if prev_end is not None else cur_end
    return episodes


def recommendations(db_path: Path | None = None, out_dir: Path | None = None) -> list[dict[str, Any]]:
    """Build open recommendations from detected incident anomalies (DB or data_engine/out/anomalies.json)."""
    path = db_path or DB_PATH
    out_p = out_dir or OUT
    anoms = db.load_anomalies(db_path=path, out_dir=out_p)
    open_anoms = [a for a in anoms if not a.get("acknowledged")]
    if not open_anoms:
        return []

    # Group by (zone_id, label)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for a in open_anoms:
        key = (a["zone_id"], a["label"])
        grouped.setdefault(key, []).append(a)

    out: list[dict[str, Any]] = []
    for idx, ((zone_id, label), items) in enumerate(grouped.items(), start=1):
        items_sorted = sorted(items, key=lambda r: (str(r.get("start") or r.get("ts")), str(r.get("end") or "")))
        kwh_excess = sum(max(0.0, float(r["excess"])) for r in items_sorted if r["metric"] == "energy")
        l_excess = sum(max(0.0, float(r["excess"])) for r in items_sorted if r["metric"] == "water")
        inr_excess = measured_inr(kwh_excess, l_excess)

        n_events = _count_occurrences(items_sorted)
        kwh_per_event = max(kwh_excess, 0.0) / n_events
        l_per_event = max(l_excess, 0.0) / n_events

        first_ts = str(items_sorted[0].get("start") or items_sorted[0].get("ts"))
        last_ts = str(items_sorted[-1].get("end") or first_ts)
        window = first_ts if first_ts == last_ts else f"{first_ts} to {last_ts}"

        tpl = _template_for(zone_id, label)
        est = estimate_annual_savings(
            kwh_per_event=kwh_per_event,
            l_per_event=l_per_event,
            label=label,
            seed=idx,
        )

        estimated_annual: dict[str, Any] = {
            "kwh": est["kwh"],
            "inr": est["inr"],
            "co2_kg": {"p50": est["co2_kg"]["p50"]},
            "kind": "estimated",
        }
        if label in ("night_leak", "overflow") or l_excess > 0:
            estimated_annual["l"] = est["l"]

        out.append(
            {
                "rec_id": f"R{idx}",
                "anomaly_id": items_sorted[-1]["anomaly_id"],
                "zone_id": zone_id,
                "label": label,
                "title": tpl["title"],
                "detail": tpl["detail"],
                "observed_excess": {
                    "kwh": round(kwh_excess, 2),
                    "l": round(l_excess, 1),
                    "inr": round(inr_excess, 2),
                    "window": window,
                    "kind": "measured",
                },
                "estimated_annual": estimated_annual,
                "assumptions": list(tpl["assumptions"]),
            }
        )

    out.sort(key=lambda r: r["estimated_annual"]["inr"]["p50"], reverse=True)
    return out
