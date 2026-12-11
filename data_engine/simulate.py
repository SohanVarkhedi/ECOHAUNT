"""History simulator. Owner: Sohan.

Generates 8 weeks of 15-minute readings for every metered zone (data_engine.physics.zone_reading),
driven by timetable, occupancy (Poisson around class size), bookings, and five injected fault
scenarios (S1-S5) plus genuine night-script events. See master doc, Data design, for the model.
"""
import sqlite3
from datetime import date, datetime, timedelta

import numpy as np
import yaml

from . import CONFIG
from .physics import zone_reading

START_DATE = date(2026, 10, 5)  # Monday, week 1 of the 8-week history

HOLIDAY_WEEK_START = date(2026, 11, 9)
HOLIDAY_WEEK_END = HOLIDAY_WEEK_START + timedelta(days=6)
EXAM_WEEK_START = date(2026, 11, 23)
EXAM_WEEK_END = EXAM_WEEK_START + timedelta(days=6)

ZONE_HOURS = {  # minute-of-day (open, close)
    "LAB": (9 * 60, 17 * 60),
    "C1A": (8 * 60 + 30, 16 * 60 + 30),
    "C1B": (8 * 60 + 30, 16 * 60 + 30),
    "STAFF": (8 * 60, 17 * 60 + 30),
    "WASH": (6 * 60, 21 * 60),
}
CAPACITY = {"LAB": 30, "C1A": 40, "C1B": 40, "STAFF": 12, "AUDI": 80, "WASH": 6}
EXAM_EVENING_ZONES = {"LAB", "C1A", "C1B"}
EXAM_EVENING = (17 * 60, 20 * 60)
SATURDAY_CUTOFF = 13 * 60

S1_WINDOWS = [  # phantom_load, LAB energy
    (datetime(2026, 10, 16, 18, 0), datetime(2026, 10, 19, 8, 0)),
    (datetime(2026, 11, 6, 18, 0), datetime(2026, 11, 9, 8, 0)),
]
S2_NIGHTS = {date(2026, 11, 17), date(2026, 11, 18), date(2026, 11, 19), date(2026, 11, 20)}
S3_EVENTS = {date(2026, 10, 14): 17 * 60, date(2026, 10, 30): 18 * 60, date(2026, 11, 20): 18 * 60}
S4_START = date(2026, 11, 2)
S4_DAYS = 14
S5_DATES = {date(2026, 10, 22), date(2026, 11, 12)}


def _day_type(d: date) -> str:
    if HOLIDAY_WEEK_START <= d <= HOLIDAY_WEEK_END:
        return "holiday"
    wd = d.weekday()
    if EXAM_WEEK_START <= d <= EXAM_WEEK_END and wd <= 4:
        return "exam"
    if wd == 5:
        return "saturday"
    if wd == 6:
        return "sunday"
    return "weekday"


def _classroom_scheduled(zone_id: str, day_type: str, minute_of_day: int) -> bool:
    open_min, close_min = ZONE_HOURS[zone_id]
    if day_type in ("sunday", "holiday"):
        base = False
    elif day_type == "saturday":
        base = open_min <= minute_of_day < min(close_min, SATURDAY_CUTOFF)
    else:
        base = open_min <= minute_of_day < close_min
    if day_type == "exam" and zone_id in EXAM_EVENING_ZONES and EXAM_EVENING[0] <= minute_of_day < EXAM_EVENING[1]:
        base = True
    return base


def _audi_window(d: date, minute_of_day: int, week_index: int):
    wd = d.weekday()
    if wd == 2 and 14 * 60 <= minute_of_day < 17 * 60:
        return True, "event"
    if wd == 4 and 15 * 60 <= minute_of_day < 18 * 60:
        return True, "event"
    if week_index >= 5 and wd in (0, 3) and EXAM_EVENING[0] <= minute_of_day < EXAM_EVENING[1]:
        return True, "rehearsal"
    return False, None


def _device_map(devices_cfg):
    m = {}
    for dv in devices_cfg:
        m.setdefault(dv["kind"], []).append(dv)
    return m


def generate_history(con: sqlite3.Connection, weeks: int = 8, seed: int = 7) -> int:
    """Fill readings + ground_truth. Return number of reading rows written."""
    rng = np.random.default_rng(seed)
    cfg = yaml.safe_load(CONFIG.read_text())
    zones_cfg = {z["zone_id"]: z for z in cfg["zones"]}

    reading_rows = []
    gt_rows = {}  # (ts, zone_id, metric) -> scenario

    def emit(ts, zone_id, metric, value, occupancy, scheduled, day_type, hour, outdoor_temp):
        reading_rows.append((ts, zone_id, metric, value, "kWh" if metric == "energy" else "L",
                              occupancy, 1 if occupancy > 0 else 0, int(scheduled), day_type, hour, outdoor_temp))

    def add_gt(ts, zone_id, metric, scenario):
        gt_rows[(ts, zone_id, metric)] = scenario

    for day_offset in range(weeks * 7):
        d = START_DATE + timedelta(days=day_offset)
        week_index = day_offset // 7
        day_type = _day_type(d)
        daily_noise = float(rng.normal(0, 1.0))
        base_dt = datetime(d.year, d.month, d.day)

        for step in range(96):
            minute_of_day = step * 15
            hour = minute_of_day // 60
            minute = minute_of_day % 60
            hour_frac = hour + minute / 60.0
            outdoor_temp = round(24 + 6 * np.sin(2 * np.pi * (hour_frac - 9) / 24) + daily_noise, 2)
            ts = f"{d.isoformat()}T{hour:02d}:{minute:02d}"
            cur_dt = base_dt + timedelta(minutes=minute_of_day)

            # ---- LAB ----
            devs = _device_map(zones_cfg["LAB"]["devices"])
            scheduled = _classroom_scheduled("LAB", day_type, minute_of_day)
            occupancy = int(rng.poisson(CAPACITY["LAB"])) if scheduled else 0
            occupied = occupancy > 0
            phantom = any(s <= cur_dt < e for s, e in S1_WINDOWS)
            # A true phantom load: PCs/monitors on standby plus chargers, not the PC bank or ACs
            # actually running -- roughly 15-30% of LAB's occupied-hours load (PC bank + lights +
            # all ACs), not a full one.
            occupied_load_kw = (devs["pc_bank"][0]["rated_kw"] + devs["tube_light"][0]["rated_kw"]
                                 + sum(ac["rated_kw"] for ac in devs["ac"]))
            phantom_kw = occupied_load_kw * rng.uniform(0.15, 0.30) if phantom else 0.0
            devices = [
                {"kw": devs["server"][0]["rated_kw"], "flow_lpm": 0, "on": True},
                {"kw": devs["tube_light"][0]["rated_kw"], "flow_lpm": 0, "on": occupied},
                {"kw": devs["pc_bank"][0]["rated_kw"], "flow_lpm": 0, "on": occupied},
                {"kw": devs["projector"][0]["rated_kw"], "flow_lpm": 0, "on": occupied and rng.random() < 0.5},
                {"kw": phantom_kw, "flow_lpm": 0, "on": phantom},
            ]
            for ac in devs["ac"]:
                devices.append({"kw": ac["rated_kw"], "flow_lpm": 0, "on": occupied and outdoor_temp > 24})
            r = zone_reading(devices, rng)
            emit(ts, "LAB", "energy", r["energy_kwh"], occupancy, scheduled, day_type, hour, outdoor_temp)
            if phantom:
                add_gt(ts, "LAB", "energy", "phantom_load")
            if day_type == "exam" and EXAM_EVENING[0] <= minute_of_day < EXAM_EVENING[1]:
                add_gt(ts, "LAB", "energy", "genuine")

            # ---- C1A ----
            devs = _device_map(zones_cfg["C1A"]["devices"])
            scheduled = _classroom_scheduled("C1A", day_type, minute_of_day)
            occupancy = int(rng.poisson(CAPACITY["C1A"])) if scheduled else 0
            occupied = occupancy > 0
            ac_on = occupied and outdoor_temp > 24
            drift_day = (d - S4_START).days
            drifting = ac_on and 0 <= drift_day < S4_DAYS
            ac_rated = devs["ac"][0]["rated_kw"]
            ac_kw = ac_rated * (1 + 0.015 * drift_day) if drifting else ac_rated
            devices = [
                {"kw": devs["tube_light"][0]["rated_kw"], "flow_lpm": 0, "on": occupied},
                {"kw": devs["fan"][0]["rated_kw"], "flow_lpm": 0, "on": occupied},
                {"kw": ac_kw, "flow_lpm": 0, "on": ac_on},
            ]
            r = zone_reading(devices, rng)
            emit(ts, "C1A", "energy", r["energy_kwh"], occupancy, scheduled, day_type, hour, outdoor_temp)
            if drifting:
                add_gt(ts, "C1A", "energy", "drift")

            # ---- C1B ----
            devs = _device_map(zones_cfg["C1B"]["devices"])
            scheduled = _classroom_scheduled("C1B", day_type, minute_of_day)
            occupancy = int(rng.poisson(CAPACITY["C1B"])) if scheduled else 0
            occupied = occupancy > 0
            devices = [
                {"kw": devs["tube_light"][0]["rated_kw"], "flow_lpm": 0, "on": occupied},
                {"kw": devs["fan"][0]["rated_kw"], "flow_lpm": 0, "on": occupied},
                {"kw": devs["smart_board"][0]["rated_kw"], "flow_lpm": 0, "on": occupied and rng.random() < 0.5},
            ]
            r = zone_reading(devices, rng)
            emit(ts, "C1B", "energy", r["energy_kwh"], occupancy, scheduled, day_type, hour, outdoor_temp)

            # ---- STAFF ----
            devs = _device_map(zones_cfg["STAFF"]["devices"])
            scheduled = _classroom_scheduled("STAFF", day_type, minute_of_day)
            occupancy = int(rng.poisson(CAPACITY["STAFF"])) if scheduled else 0
            occupied = occupancy > 0
            cooler = devs["water_cooler"][0]
            cooler_on = day_type in ("weekday", "exam") and 8 * 60 <= minute_of_day < 17 * 60 + 30
            devices = [
                {"kw": devs["tube_light"][0]["rated_kw"], "flow_lpm": 0, "on": occupied},
                {"kw": devs["ac"][0]["rated_kw"], "flow_lpm": 0, "on": occupied and outdoor_temp > 24},
                {"kw": devs["fridge"][0]["rated_kw"], "flow_lpm": 0, "on": True},
                {"kw": cooler["rated_kw"] if cooler_on else 0,
                 "flow_lpm": cooler["rated_lpm"] * 0.05 if cooler_on else 0, "on": cooler_on},
            ]
            r = zone_reading(devices, rng)
            emit(ts, "STAFF", "energy", r["energy_kwh"], occupancy, scheduled, day_type, hour, outdoor_temp)
            emit(ts, "STAFF", "water", r["water_l"], occupancy, scheduled, day_type, hour, outdoor_temp)

            # ---- WASH ----
            devs = _device_map(zones_cfg["WASH"]["devices"])
            scheduled = _classroom_scheduled("WASH", day_type, minute_of_day)
            occupancy = int(rng.poisson(CAPACITY["WASH"])) if scheduled else 0
            occupied = occupancy > 0
            geyser_on = day_type in ("weekday", "exam") and 6 * 60 <= minute_of_day < 9 * 60
            cleaning = day_type not in ("sunday", "holiday") and 6 * 60 <= minute_of_day < 6 * 60 + 30
            leak = d in S2_NIGHTS and minute_of_day < 5 * 60
            devices = [{"kw": devs["geyser"][0]["rated_kw"], "flow_lpm": 0, "on": geyser_on}]
            if occupied:
                target_l = rng.uniform(15, 40)
                weights = rng.uniform(0.2, 1.0, size=3)
                weights = weights / weights.sum()
                for w in weights:
                    devices.append({"kw": 0, "flow_lpm": float(w) * target_l / 15, "on": True})
            if cleaning:
                extra_l = rng.uniform(20, 35)
                devices.append({"kw": 0, "flow_lpm": extra_l / 15, "on": True})
            if leak:
                devices.append({"kw": 0, "flow_lpm": 6.7, "on": True})
            r = zone_reading(devices, rng)
            emit(ts, "WASH", "energy", r["energy_kwh"], occupancy, scheduled, day_type, hour, outdoor_temp)
            emit(ts, "WASH", "water", r["water_l"], occupancy, scheduled, day_type, hour, outdoor_temp)
            if cleaning:
                add_gt(ts, "WASH", "water", "genuine")
            if leak:
                add_gt(ts, "WASH", "water", "night_leak")

            # ---- AUDI ----
            audi_scheduled, audi_kind = _audi_window(d, minute_of_day, week_index)
            occupancy = int(rng.poisson(CAPACITY["AUDI"])) if audi_scheduled else 0
            occupied = occupancy > 0
            devs = _device_map(zones_cfg["AUDI"]["devices"])
            event_end = S3_EVENTS.get(d)
            empty_powered = event_end is not None and event_end <= minute_of_day < event_end + 180
            devices = [
                {"kw": devs["stage_light"][0]["rated_kw"], "flow_lpm": 0, "on": occupied},
                {"kw": devs["sound_system"][0]["rated_kw"], "flow_lpm": 0, "on": occupied},
                {"kw": devs["ac"][0]["rated_kw"], "flow_lpm": 0, "on": occupied or empty_powered},
            ]
            r = zone_reading(devices, rng)
            emit(ts, "AUDI", "energy", r["energy_kwh"], occupancy, audi_scheduled, day_type, hour, outdoor_temp)
            if audi_kind == "rehearsal":
                add_gt(ts, "AUDI", "energy", "genuine")
            if empty_powered:
                add_gt(ts, "AUDI", "energy", "empty_but_powered")

            # ---- PUMP ----
            devs = _device_map(zones_cfg["PUMP"]["devices"])
            pump_scheduled = 5 * 60 + 30 <= minute_of_day < 6 * 60 + 30
            overflow = d in S5_DATES and 13 * 60 <= minute_of_day < 13 * 60 + 45
            tank_rated = devs["tap"][0]["rated_lpm"]
            tank_flow = tank_rated * 6 if overflow else (tank_rated if pump_scheduled else 0)
            devices = [
                {"kw": devs["pump"][0]["rated_kw"], "flow_lpm": 0, "on": pump_scheduled},
                {"kw": 0, "flow_lpm": tank_flow, "on": pump_scheduled or overflow},
            ]
            r = zone_reading(devices, rng)
            emit(ts, "PUMP", "energy", r["energy_kwh"], 0, pump_scheduled, day_type, hour, outdoor_temp)
            emit(ts, "PUMP", "water", r["water_l"], 0, pump_scheduled, day_type, hour, outdoor_temp)
            if overflow:
                add_gt(ts, "PUMP", "water", "overflow")

    con.executemany("insert into readings values (?,?,?,?,?,?,?,?,?,?,?)", reading_rows)
    con.executemany(
        "insert or replace into ground_truth values (?,?,?,?)",
        [(ts, z, m, s) for (ts, z, m), s in gt_rows.items()],
    )
    return len(reading_rows)
