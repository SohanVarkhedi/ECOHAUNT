"""Game World for one night. Owner: Siddharth. Sohan's RL agent imports this.

Contract: CONTRACTS.md section 3. Readings MUST come from data_engine.physics.zone_reading so the
game looks like the detector's training data.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from data_engine.physics import STEP_HOURS, STEP_MINUTES, zone_reading

from ..recommend import ZONE_NAMES, outcome_recommendation
from ..savings import measured_co2_kg, measured_inr
from .rules import POINTS, judge

ROOT = Path(__file__).resolve().parents[3]
LEVELS_DIR = Path(__file__).resolve().parent / "levels"
SCHOOL_YAML = ROOT / "data_engine" / "config" / "school.yaml"

# Corridor walking distance in game steps between zone doors (symmetric).
ZONE_ORDER = ["CABIN", "PUMP", "AUDI", "WASH", "LAB", "C1A", "C1B", "STAFF"]

MAX_STEP = 48  # 18:00 (step 0) .. 06:00 (step 48)


def _load_school_config() -> list[dict[str, Any]]:
    data = yaml.safe_load(SCHOOL_YAML.read_text(encoding="utf-8"))
    return data["zones"]


def _clock_to_step(clock: str) -> int:
    """Convert a night clock '18:00'..'06:00' to step index 0..48."""
    hh, mm = (int(p) for p in clock.split(":"))
    total_min = hh * 60 + mm
    if total_min < 18 * 60:
        total_min += 24 * 60
    return (total_min - 18 * 60) // STEP_MINUTES


def _step_to_clock(step: int) -> str:
    total_min = (18 * 60 + step * STEP_MINUTES) % (24 * 60)
    return f"{total_min // 60:02d}:{total_min % 60:02d}"


def _step_to_hour(step: int) -> int:
    return ((18 * 60 + step * STEP_MINUTES) // 60) % 24


def _outdoor_temp(step: int) -> float:
    """Simple smooth Bengaluru night temperature curve (26C at 18:00 -> 19C at 05:00)."""
    hour_offset = step * STEP_HOURS  # 0 .. 12
    temp = 26.0 - 7.0 * np.sin(np.pi * min(hour_offset, 11.0) / 11.0)
    return round(float(temp), 1)


def list_levels() -> list[dict[str, Any]]:
    out = []
    for p in sorted(LEVELS_DIR.glob("level*.json")):
        n = json.loads(p.read_text(encoding="utf-8"))
        out.append(
            {
                "level_id": n["level_id"],
                "n": int(n["level_id"][-1]),
                "title": n["title"],
                "blurb": n.get("blurb", ""),
                "minutes": n.get("minutes", 5),
            }
        )
    return out


def load_night(level_id: str) -> dict[str, Any]:
    return json.loads((LEVELS_DIR / f"{level_id}.json").read_text(encoding="utf-8"))


# Candidate fault and genuine-trap templates for Level 5 random_night(seed)
_RANDOM_FAULTS: list[dict[str, Any]] = [
    {
        "zone_id": "LAB",
        "device_ids": ["LAB-PC_BANK-1", "LAB-AC-1", "LAB-AC-2"],
        "scenario": "phantom_load",
        "effect": {"on": True},
        "best_action": "set_timer",
        "ok_actions": ["switch_off"],
        "clue": None,
    },
    {
        "zone_id": "C1B",
        "device_ids": ["C1B-LIGHT-1", "C1B-FAN-1"],
        "scenario": "empty_but_powered",
        "effect": {"on": True},
        "best_action": "switch_off",
        "ok_actions": ["set_timer"],
        "clue": None,
    },
    {
        "zone_id": "STAFF",
        "device_ids": ["STAFF-AC-1", "STAFF-COOLER-1"],
        "scenario": "phantom_load",
        "effect": {"on": True},
        "best_action": "set_timer",
        "ok_actions": ["switch_off"],
        "clue": None,
    },
    {
        "zone_id": "AUDI",
        "device_ids": ["AUDI-AC-1", "AUDI-STAGE-1"],
        "scenario": "empty_but_powered",
        "effect": {"on": True},
        "best_action": "switch_off",
        "ok_actions": ["set_timer"],
        "clue": {
            "text": "Annual day rehearsal ended at 20:00 (booking sheet)",
            "object": "booking_sheet_audi",
        },
    },
    {
        "zone_id": "WASH",
        "device_ids": ["WASH-CISTERN-1"],
        "scenario": "night_leak",
        "effect": {"on": True, "flow_lpm": 7.5},
        "best_action": "report_maintenance",
        "ok_actions": ["switch_off"],
        "clue": None,
    },
    {
        "zone_id": "PUMP",
        "device_ids": ["PUMP-PUMP-1", "PUMP-TANK-1"],
        "scenario": "overflow",
        "effect": {"on": True},
        "best_action": "report_maintenance",
        "ok_actions": ["switch_off"],
        "clue": {
            "text": "Pump only runs 05:30-06:30 (pump room schedule)",
            "object": "pump_schedule",
        },
    },
    {
        "zone_id": "C1A",
        "device_ids": ["C1A-AC-1"],
        "scenario": "drift",
        "effect": {"on": True, "kw_mult": 1.45},
        "best_action": "report_maintenance",
        "ok_actions": ["switch_off", "set_timer"],
        "clue": None,
    },
]

_RANDOM_TRAPS: list[dict[str, Any]] = [
    {
        "zone_id": "LAB",
        "device_ids": ["LAB-LIGHT-1", "LAB-PC_BANK-1"],
        "scenario": "genuine",
        "effect": {"on": True},
        "occupancy": 18,
        "scheduled": True,
        "best_action": "leave_on",
        "ok_actions": [],
        "clue": {
            "text": "Evening coding club until 20:30 (notice board)",
            "object": "notice_board",
        },
    },
    {
        "zone_id": "AUDI",
        "device_ids": ["AUDI-STAGE-1", "AUDI-SOUND-1"],
        "scenario": "genuine",
        "effect": {"on": True},
        "occupancy": 24,
        "scheduled": True,
        "best_action": "leave_on",
        "ok_actions": [],
        "clue": {
            "text": "Drama rehearsal booked 18:30-21:00 (booking sheet)",
            "object": "booking_sheet_audi",
        },
    },
    {
        "zone_id": "STAFF",
        "device_ids": ["STAFF-FRIDGE-1"],
        "scenario": "genuine",
        "effect": {"on": True},
        "occupancy": 0,
        "scheduled": False,
        "best_action": "leave_on",
        "ok_actions": [],
        "clue": {
            "text": "Do not switch off fridge: lab vaccines & milk stored (fridge note)",
            "object": "fridge_note",
        },
    },
    {
        "zone_id": "WASH",
        "device_ids": ["WASH-TAP-1"],
        "scenario": "genuine",
        "effect": {"on": True, "flow_lpm": 4.0},
        "occupancy": 2,
        "scheduled": True,
        "best_action": "leave_on",
        "ok_actions": [],
        "clue": {
            "text": "Cleaning crew mopping 19:00-20:00 (cleaning rota)",
            "object": "cleaning_rota",
        },
    },
]


def random_night(seed: int) -> dict[str, Any]:
    """Level 5: 2-4 random faults + 1-2 genuine traps; same shape as level files; night_id = f'seed{seed}'."""
    rng = np.random.default_rng(int(seed))
    n_faults = int(rng.integers(2, 5))
    n_traps = int(rng.integers(1, 3))

    fault_idxs = rng.choice(len(_RANDOM_FAULTS), size=n_faults, replace=False)
    used_zones: set[str] = set()
    events: list[dict[str, Any]] = []
    eid = 1

    start_choices = ["18:30", "19:00", "19:30", "20:00", "21:00", "22:00", "00:30", "01:30"]
    for idx in fault_idxs:
        tpl = dict(_RANDOM_FAULTS[int(idx)])
        used_zones.add(tpl["zone_id"])
        if tpl["scenario"] in ("night_leak", "overflow"):
            at = str(rng.choice(["23:00", "00:00", "00:30", "01:00"]))
        elif tpl["scenario"] == "empty_but_powered":
            at = "20:00"
        else:
            at = str(rng.choice(start_choices[:5]))
        events.append(
            {
                "event_id": f"E{eid}",
                "at": at,
                "until": "06:00",
                "zone_id": tpl["zone_id"],
                "device_ids": list(tpl["device_ids"]),
                "scenario": tpl["scenario"],
                "effect": dict(tpl["effect"]),
                "best_action": tpl["best_action"],
                "ok_actions": list(tpl["ok_actions"]),
                "clue": dict(tpl["clue"]) if tpl["clue"] else None,
            }
        )
        eid += 1

    avail_traps = [t for t in _RANDOM_TRAPS if t["zone_id"] not in used_zones]
    if not avail_traps:
        avail_traps = list(_RANDOM_TRAPS)
    trap_idxs = rng.choice(len(avail_traps), size=min(n_traps, len(avail_traps)), replace=False)
    for idx in trap_idxs:
        tpl = dict(avail_traps[int(idx)])
        ev = {
            "event_id": f"E{eid}",
            "at": "18:00" if tpl["zone_id"] != "WASH" else "19:00",
            "until": "06:00" if tpl["zone_id"] == "STAFF" else "20:30",
            "zone_id": tpl["zone_id"],
            "device_ids": list(tpl["device_ids"]),
            "scenario": "genuine",
            "effect": dict(tpl["effect"]),
            "best_action": "leave_on",
            "ok_actions": [],
            "clue": dict(tpl["clue"]) if tpl["clue"] else None,
        }
        if "occupancy" in tpl:
            ev["occupancy"] = tpl["occupancy"]
        if "scheduled" in tpl:
            ev["scheduled"] = tpl["scheduled"]
        events.append(ev)
        eid += 1

    return {
        "night_id": f"seed{seed}",
        "level_id": "level5",
        "title": "Night shift challenge",
        "blurb": "Random faults across the whole school. Race the AI warden.",
        "minutes": 5,
        "day_type": "weekday",
        "date": "2026-11-07",
        "start": "18:00",
        "end": "06:00",
        "step_min": STEP_MINUTES,
        "seed": int(seed),
        "briefing": [
            {
                "speaker": "Facilities head",
                "text": "Full school shift tonight — anything can go wrong, and some rooms are legitimately booked.",
            },
            {
                "speaker": "Facilities head",
                "text": "Check the clues before switching off. Beat the AI ghost warden before dawn.",
            },
        ],
        "events": events,
    }


class World:
    """Deterministic simulation of one night given night['seed']."""

    def __init__(self, night: dict[str, Any]):
        self.night = night
        self.night_id: str = night["night_id"]
        self.day_type: str = night.get("day_type", "weekday")
        self.rng = np.random.default_rng(int(night.get("seed", 0)))
        self.step_n: int = 0
        self._last_step: int = -1

        self._zones_cfg = _load_school_config()
        self._zones_by_id: dict[str, dict[str, Any]] = {z["zone_id"]: z for z in self._zones_cfg}

        # Live device state keyed by device_id
        self._devices: dict[str, dict[str, Any]] = {}
        for z in self._zones_cfg:
            for d in z.get("devices", []):
                self._devices[d["device_id"]] = {
                    "device_id": d["device_id"],
                    "zone_id": z["zone_id"],
                    "kind": d["kind"],
                    "label": d["label"],
                    "rated_kw": float(d["rated_kw"]),
                    "rated_lpm": float(d["rated_lpm"]),
                    "always_on": bool(d.get("always_on", False)),
                    "on": bool(d.get("always_on", False)),
                    "kw": float(d["rated_kw"]) if d.get("always_on", False) else 0.0,
                    "flow_lpm": float(d["rated_lpm"]) if d.get("always_on", False) else 0.0,
                }

        # Precompute event step spans
        self._events: list[dict[str, Any]] = []
        for ev in night.get("events", []):
            e = dict(ev)
            e["_start_step"] = _clock_to_step(ev["at"])
            e["_end_step"] = _clock_to_step(ev["until"])
            self._events.append(e)

        # Action & mitigation tracking
        self._mitigated_events: set[str] = set()       # stopped immediately
        self._pending_maintenance: dict[str, int] = {}  # event_id -> step when maintenance takes effect
        self._event_results: dict[str, dict[str, Any]] = {}  # event_id -> {result, points, ...}
        self._extra_false_alarms: list[dict[str, Any]] = []
        self._device_locked_off: set[str] = set()
        self._event_devices_off: dict[str, set[str]] = {}  # event_id -> devices switched off for that event only

        # Cumulative measured totals
        self._kwh_saved: float = 0.0
        self._l_saved: float = 0.0
        self._kwh_wasted: float = 0.0
        self._l_wasted: float = 0.0

        # Precompute baseline_if_nobody (what faults would waste over the whole night)
        base_kwh = 0.0
        base_l = 0.0
        for ev in self._events:
            if ev["scenario"] == "genuine":
                continue
            steps = max(0, ev["_end_step"] - ev["_start_step"])
            ev_kw, ev_lpm = self._event_rates(ev)
            base_kwh += ev_kw * STEP_HOURS * steps
            base_l += ev_lpm * STEP_MINUTES * steps
        self._baseline_kwh = round(base_kwh, 2)
        self._baseline_l = round(base_l, 1)
        self._baseline_inr = round(measured_inr(base_kwh, base_l), 2)

    def _device_effect_rates(self, d: dict[str, Any], eff: dict[str, Any]) -> tuple[float, float]:
        """Return (kw, flow_lpm) for one device under an event effect.

        Scalar `kw` overrides only apply to electric devices (rated_kw > 0) and scalar
        `flow_lpm` overrides only apply to water devices (rated_lpm > 0), preventing
        multi-device events (e.g. PUMP-PUMP-1 + PUMP-TANK-1) from double-counting.
        """
        if not eff.get("on", True):
            return 0.0, 0.0
        kw_mult = float(eff.get("kw_mult", 1.0))
        if "kw" in eff:
            kw = float(eff["kw"]) if d["rated_kw"] > 0 else 0.0
        else:
            kw = d["rated_kw"] * kw_mult
        if "flow_lpm" in eff:
            lpm = float(eff["flow_lpm"]) if d["rated_lpm"] > 0 else 0.0
        else:
            lpm = d["rated_lpm"]
        return kw, lpm

    def _event_rates(self, ev: dict[str, Any], respect_locks: bool = False) -> tuple[float, float]:
        """Return (total_kw, total_lpm) added by an event."""
        eff = ev.get("effect") or {}
        ev_off = self._event_devices_off.get(ev["event_id"], ()) if respect_locks else ()
        total_kw = 0.0
        total_lpm = 0.0
        for did in ev.get("device_ids", []):
            d = self._devices.get(did)
            if not d:
                continue
            if respect_locks and (did in self._device_locked_off or did in ev_off):
                continue
            kw, lpm = self._device_effect_rates(d, eff)
            total_kw += kw
            total_lpm += lpm
        return total_kw, total_lpm

    def _is_event_active(self, ev: dict[str, Any], step: int) -> bool:
        if ev["event_id"] in self._mitigated_events:
            return False
        return ev["_start_step"] <= step < ev["_end_step"]

    def _sync_state_for_step(self, step: int) -> dict[str, tuple[int, bool]]:
        """Update device states for this step; return {zone_id: (occupancy, scheduled)}."""
        # Complete any maintenance actions whose 1-step delay has elapsed
        done_maint = [eid for eid, ready_step in self._pending_maintenance.items() if step >= ready_step]
        for eid in done_maint:
            self._mitigated_events.add(eid)
            del self._pending_maintenance[eid]

        # Reset to base after-hours state
        for d in self._devices.values():
            if d["always_on"] and d["device_id"] not in self._device_locked_off:
                d["on"] = True
                d["kw"] = d["rated_kw"]
                d["flow_lpm"] = d["rated_lpm"]
            else:
                d["on"] = False
                d["kw"] = 0.0
                d["flow_lpm"] = 0.0

        zone_ctx: dict[str, tuple[int, bool]] = {z["zone_id"]: (0, False) for z in self._zones_cfg}

        # Apply active events
        for ev in self._events:
            if not self._is_event_active(ev, step):
                continue
            eff = ev.get("effect") or {}
            ev_off = self._event_devices_off.get(ev["event_id"], ())
            step_kw = 0.0
            step_lpm = 0.0
            for did in ev.get("device_ids", []):
                d = self._devices.get(did)
                if not d or did in self._device_locked_off or did in ev_off:
                    continue
                is_on = bool(eff.get("on", True))
                kw, lpm = self._device_effect_rates(d, eff)
                d["on"] = is_on
                d["kw"] = kw
                d["flow_lpm"] = lpm
                if is_on:
                    step_kw += kw
                    step_lpm += lpm

            if ev["scenario"] == "genuine":
                # Genuine events with non-always-on devices represent scheduled evening activity
                has_non_always = any(
                    not self._devices[did]["always_on"]
                    for did in ev.get("device_ids", [])
                    if did in self._devices
                )
                occ = int(ev.get("occupancy", 15 if has_non_always else 0))
                sched = bool(ev.get("scheduled", has_non_always))
                prev_occ, prev_sched = zone_ctx[ev["zone_id"]]
                zone_ctx[ev["zone_id"]] = (max(prev_occ, occ), prev_sched or sched)
            else:
                # Accumulate actual waste during this step only for fault devices that are actually on
                self._kwh_wasted += step_kw * STEP_HOURS
                self._l_wasted += step_lpm * STEP_MINUTES

        return zone_ctx

    def step(self) -> dict[str, Any]:
        """Advance one 15-minute step. Raises StopIteration after 06:00 (step 48)."""
        if self.step_n > MAX_STEP:
            raise StopIteration

        cur = self.step_n
        self._last_step = cur
        zone_ctx = self._sync_state_for_step(cur)

        zones_out: list[dict[str, Any]] = []
        for z in self._zones_cfg:
            zid = z["zone_id"]
            if not z.get("metrics"):
                continue  # CABIN has no meter
            z_devs = [
                {"kw": d["kw"], "flow_lpm": d["flow_lpm"], "on": d["on"]}
                for d in self._devices.values()
                if d["zone_id"] == zid
            ]
            reading = zone_reading(z_devs, self.rng)
            occ, sched = zone_ctx[zid]
            zones_out.append(
                {
                    "zone_id": zid,
                    "energy_kwh": reading["energy_kwh"],
                    "water_l": reading["water_l"],
                    "occupancy": occ,
                    "scheduled": sched,
                }
            )

        out = {
            "clock": _step_to_clock(cur),
            "step": cur,
            "day_type": self.day_type,
            "hour": _step_to_hour(cur),
            "outdoor_temp_c": _outdoor_temp(cur),
            "zones": zones_out,
        }
        self.step_n += 1
        return out

    def _find_event_for_device(self, device_id: str, step: int) -> dict[str, Any] | None:
        # Prefer currently active event on this device
        for ev in self._events:
            if device_id in ev.get("device_ids", []) and ev["_start_step"] <= step < ev["_end_step"]:
                return ev
        return None

    def apply_action(self, device_id: str, action: str) -> dict[str, Any]:
        """Apply a player action to a device and return Outcome dict (ws_outcome without 'type')."""
        cur = max(0, self._last_step)
        clock = _step_to_clock(cur)
        dev = self._devices.get(device_id)
        zone_id = dev["zone_id"] if dev else device_id.split("-")[0]
        ev = self._find_event_for_device(device_id, cur)

        result = judge(ev, action)
        event_id = ev["event_id"] if ev else None

        kwh_saved = 0.0
        l_saved = 0.0
        already_mitigated = bool(
            ev and (ev["event_id"] in self._mitigated_events or ev["event_id"] in self._pending_maintenance)
        )
        already_scored = bool(ev and ev["event_id"] in self._event_results)

        if ev is not None:
            if already_scored or already_mitigated:
                # Score only the first action per event; repeat actions and already-fixed devices score 0.
                pts = 0.0
            else:
                pts = POINTS[result]
                if ev["scenario"] == "genuine":
                    if action != "leave_on":
                        # Player wrongly turned off a genuine load: only lock permanently if always_on;
                        # otherwise scope the off-state to this event so later events aren't blocked.
                        if dev and dev["always_on"]:
                            self._device_locked_off.add(device_id)
                        else:
                            self._event_devices_off.setdefault(ev["event_id"], set()).add(device_id)
                        if dev:
                            dev["on"] = False
                            dev["kw"] = 0.0
                            dev["flow_lpm"] = 0.0
                else:
                    # Real fault event
                    if action in ("switch_off", "set_timer", "report_maintenance"):
                        ev_kw, ev_lpm = self._event_rates(ev, respect_locks=True)
                        first_future = 0 if self._last_step < 0 else cur + 1
                        if action == "report_maintenance":
                            ready_step = first_future + 1  # stops after 1 full future step
                            remaining_steps = max(0, ev["_end_step"] - ready_step)
                            self._pending_maintenance[ev["event_id"]] = ready_step
                        else:
                            remaining_steps = max(0, ev["_end_step"] - first_future)
                            self._mitigated_events.add(ev["event_id"])
                            for did in ev.get("device_ids", []):
                                if action == "set_timer":
                                    self._device_locked_off.add(did)
                                d = self._devices.get(did)
                                if d:
                                    d["on"] = False
                                    d["kw"] = 0.0
                                    d["flow_lpm"] = 0.0

                        raw_kwh = ev_kw * STEP_HOURS * remaining_steps
                        raw_l = ev_lpm * STEP_MINUTES * remaining_steps
                        kwh_saved = round(raw_kwh, 2)
                        l_saved = round(raw_l, 1)
                        self._kwh_saved += raw_kwh
                        self._l_saved += raw_l

                self._event_results[ev["event_id"]] = {
                    "event_id": ev["event_id"],
                    "zone_id": zone_id,
                    "result": result,
                    "points": pts,
                }
        else:
            # No active event on this device
            if action == "leave_on":
                # Leaving an already-normal device on is a no-op and scores 0
                pts = 0.0
            else:
                # Extra false alarm penalizes score() and report()
                pts = -round(1.0 - POINTS["false_alarm"], 2)
                if dev and dev["always_on"]:
                    self._device_locked_off.add(device_id)
                    dev["on"] = False
                    dev["kw"] = 0.0
                    dev["flow_lpm"] = 0.0
                self._extra_false_alarms.append(
                    {
                        "event_id": f"NONE-{device_id}",
                        "zone_id": zone_id,
                        "device_id": device_id,
                        "result": result,
                        "points": pts,
                    }
                )

        inr_effect = round(measured_inr(kwh_saved, l_saved), 2)
        zname = ZONE_NAMES.get(zone_id, zone_id)
        scenario = ev["scenario"] if ev else "unusual"

        saved_parts: list[str] = []
        if kwh_saved > 0:
            saved_parts.append(f"{kwh_saved:.1f} kWh")
        if l_saved > 0:
            saved_parts.append(f"{l_saved:,.0f} L")
        saved_phrase = " and ".join(saved_parts)

        if result == "false_alarm":
            msg = f"False alarm in {zname}: {device_id} was legitimate or already normal."
        elif action == "leave_on":
            msg = f"Left {device_id} on in {zname}."
        elif action == "report_maintenance":
            if saved_phrase:
                msg = (
                    f"Maintenance ticket logged for {zname} ({device_id}). "
                    f"Stops the issue shortly, saving about {saved_phrase} before morning."
                )
            else:
                msg = f"Maintenance ticket logged for {zname} ({device_id})."
        else:
            if saved_phrase:
                msg = (
                    f"{action.replace('_', ' ').capitalize()} applied on {device_id} in {zname}. "
                    f"Saves about {saved_phrase} before morning."
                )
            else:
                msg = f"{action.replace('_', ' ').capitalize()} applied on {device_id} in {zname}."

        rec = outcome_recommendation(
            zone_id=zone_id,
            scenario=scenario if scenario != "genuine" else "phantom_load",
            kwh_per_event=kwh_saved,
            l_per_event=l_saved,
            seed=int(self.night.get("seed", 0)),
        )

        return {
            "event_id": event_id or f"NONE-{device_id}",
            "clock": clock,
            "zone_id": zone_id,
            "device_id": device_id,
            "action": action,
            "result": result,
            "points": pts,
            "inr_effect": inr_effect,
            "kwh_saved": kwh_saved,
            "l_saved": l_saved,
            "message": msg,
            "recommendation": rec,
        }

    def devices(self) -> list[dict[str, Any]]:
        """Return current device states for ticks and RL."""
        return [
            {
                "device_id": d["device_id"],
                "zone_id": d["zone_id"],
                "kind": d["kind"],
                "on": d["on"],
                "flow_lpm": round(d["flow_lpm"], 2),
                "kw": round(d["kw"], 3),
            }
            for d in self._devices.values()
        ]

    def _current_points(self, finalize: bool = False) -> tuple[float, list[dict[str, Any]]]:
        items: list[dict[str, Any]] = []
        total = 0.0
        for ev in self._events:
            eid = ev["event_id"]
            if eid in self._event_results:
                it = dict(self._event_results[eid])
            elif finalize:
                if ev["scenario"] == "genuine":
                    it = {"event_id": eid, "zone_id": ev["zone_id"], "result": "fixed_right", "points": POINTS["fixed_right"]}
                else:
                    it = {"event_id": eid, "zone_id": ev["zone_id"], "result": "missed", "points": POINTS["missed"]}
            else:
                continue
            items.append(it)
            total += it["points"]
        for fa in self._extra_false_alarms:
            items.append(
                {
                    "event_id": fa["event_id"],
                    "zone_id": fa["zone_id"],
                    "result": fa["result"],
                    "points": fa["points"],
                }
            )
            total += fa["points"]
        return round(total, 2), items

    def score(self) -> dict[str, Any]:
        pts, _ = self._current_points(finalize=False)
        inr_saved = round(measured_inr(self._kwh_saved, self._l_saved), 2)
        inr_wasted = round(measured_inr(self._kwh_wasted, self._l_wasted), 2)
        return {
            "points": pts,
            "inr_saved": inr_saved,
            "inr_wasted": inr_wasted,
            "kwh_saved": round(self._kwh_saved, 2),
            "l_saved": round(self._l_saved, 1),
            "co2_kg_saved": measured_co2_kg(self._kwh_saved),
        }

    def report(self) -> dict[str, Any]:
        """Dawn report comparing measured totals vs baseline_if_nobody and skill breakdown."""
        pts, items = self._current_points(finalize=True)
        max_pts = round(float(len(self._events)), 2)

        def _skill_avg(scenarios: set[str]) -> float | None:
            vals = []
            by_eid = {it["event_id"]: it["points"] for it in items}
            for ev in self._events:
                if ev["scenario"] in scenarios:
                    vals.append(by_eid.get(ev["event_id"], 0.0))
            return round(sum(vals) / len(vals), 2) if vals else None

        sc = self.score()
        return {
            "night_id": self.night_id,
            "totals": {
                "points": pts,
                "max_points": max_pts,
                "inr_saved": sc["inr_saved"],
                "inr_wasted": sc["inr_wasted"],
                "kwh_saved": sc["kwh_saved"],
                "l_saved": sc["l_saved"],
                "co2_kg_saved": sc["co2_kg_saved"],
            },
            "baseline_if_nobody": {
                "inr_wasted": self._baseline_inr,
                "kwh": self._baseline_kwh,
                "l": self._baseline_l,
            },
            "by_skill": {
                "phantom": _skill_avg({"phantom_load", "empty_but_powered", "drift"}),
                "water": _skill_avg({"night_leak", "overflow"}),
                "judgement": _skill_avg({"genuine"}),
            },
            "items": items,
            "ghost": None,
        }

    def distance(self, zone_a: str, zone_b: str) -> int:
        """Walking steps between two zones (symmetric corridor model)."""
        return abs(ZONE_ORDER.index(zone_a) - ZONE_ORDER.index(zone_b))
