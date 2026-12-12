"""Checks fixtures (always) and real outputs in data_engine/out/ (when present) against the contracts.

Run: make check. Add a rule here in the same contract-change PR that adds a field.
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "contracts" / "fixtures"
OUT = ROOT / "data_engine" / "out"

ZONES = {"LAB", "C1A", "C1B", "STAFF", "AUDI", "WASH", "PUMP", "CABIN"}
ACTIONS = {"switch_off", "set_timer", "report_maintenance", "leave_on"}
RESULTS = {"fixed_right", "partial_fix", "false_alarm", "missed"}
CLUES = {"notice_board", "booking_sheet_audi", "server_sticker", "cleaning_rota", "pump_schedule", "fridge_note"}
LABELS = {"phantom_load", "empty_but_powered", "night_leak", "overflow", "drift", "unusual", "genuine"}

# file -> required top-level keys (dict) or required keys of each item (list)
REQUIRED = {
    "zones.json": ["zone_id", "name", "metrics", "map", "devices"],
    "levels.json": ["level_id", "n", "title", "blurb", "minutes"],
    "night_level1.json": ["night_id", "level_id", "title", "day_type", "start", "end", "step_min", "seed", "briefing", "events"],
    "session_created.json": ["session_id", "night"],
    "ws_tick.json": ["type", "session_id", "clock", "step", "zones", "devices", "score", "ghost"],
    "ws_alert.json": ["type", "alert_id", "clock", "zone_id", "metric", "actual", "expected", "robust_z", "iforest", "confidence", "label", "message"],
    "ws_outcome.json": ["type", "event_id", "clock", "zone_id", "device_id", "action", "result", "points", "inr_effect", "message"],
    "ws_report.json": ["type", "session_id", "night_id", "totals", "baseline_if_nobody", "by_skill", "items"],
    "readings_lab_energy.json": ["ts", "value", "expected", "occupancy", "scheduled", "anomaly_id"],
    "anomalies.json": ["anomaly_id", "zone_id", "metric", "label", "start", "end", "n_intervals", "actual_total", "expected_total", "excess", "robust_z_max", "iforest", "confidence", "explanation"],
    "recommendations.json": ["rec_id", "zone_id", "label", "title", "detail", "observed_excess", "estimated_annual", "assumptions"],
    "assumptions.json": ["key", "label", "value", "unit", "basis"],
    "summary.json": ["as_of", "kpis", "zones", "priority"],
    "scorecard.json": ["scenarios", "false_alarms_per_week", "confirmed_high", "confirmed_total", "genuine_high", "genuine_total", "ablation", "drift_trace"],
    "montecarlo.json": ["runs", "policies", "p_ai_beats_status_quo"],
    "rl.json": ["algorithm", "episodes", "learning_curve", "baselines"],
    "ghost_level5_seed42.json": ["night_id", "path", "actions", "score"],
    "leaderboard.json": ["player", "points", "inr_saved", "mode"],
    "ws_feed.json": ["type", "clock", "zone_id", "text"],
    "ws_zone_update.json": ["type", "zone_id", "status", "ratio"],
    "join.json": ["url", "qr_svg"],
    "model_card.json": ["version", "trained_at", "baseline", "robust_z", "iforest", "cusum"],
    "results_comparison.json": ["night_id", "title", "entries"],
    "results_detection.json": ["model_version", "baseline_model", "false_alarms_per_week", "scenarios", "per_zone"],
    "forecast.json": ["as_of", "horizon_hours", "basis", "zones"],
}
EVENT_KEYS = ["event_id", "at", "until", "zone_id", "device_ids", "scenario", "effect", "best_action", "ok_actions", "clue"]

errors = []


def need(obj, keys, where):
    for k in keys:
        if k not in obj:
            errors.append(f"{where}: missing key '{k}'")


def check_doc(name, doc):
    keys = REQUIRED[name]
    items = doc if isinstance(doc, list) else [doc]
    for i, it in enumerate(items):
        need(it, keys, f"{name}[{i}]")


def check_night(night, where):
    need(night, REQUIRED["night_level1.json"], where)
    for e in night.get("events", []):
        need(e, EVENT_KEYS, f"{where} event {e.get('event_id')}")
        if e.get("zone_id") not in ZONES:
            errors.append(f"{where}: bad zone {e.get('zone_id')}")
        if e.get("scenario") not in LABELS:
            errors.append(f"{where}: bad scenario {e.get('scenario')}")
        if e.get("clue") and e["clue"].get("object") not in CLUES:
            errors.append(f"{where}: bad clue object {e['clue'].get('object')}")
        for a in [e.get("best_action"), *e.get("ok_actions", [])]:
            if a not in ACTIONS:
                errors.append(f"{where}: bad action {a}")


for name in REQUIRED:
    p = FIX / name
    if not p.exists():
        errors.append(f"fixture missing: {name}")
        continue
    check_doc(name, json.loads(p.read_text()))

check_night(json.loads((FIX / "night_level1.json").read_text()), "fixture night_level1")
for z in json.loads((FIX / "zones.json").read_text()):
    if z["zone_id"] not in ZONES:
        errors.append(f"zones.json: unknown zone {z['zone_id']}")
if json.loads((FIX / "ws_outcome.json").read_text())["result"] not in RESULTS:
    errors.append("ws_outcome.json: bad result")

# Real outputs, if Data has built them
levels_dir = ROOT / "backend" / "app" / "game" / "levels"
for p in sorted(levels_dir.glob("*.json")):
    check_night(json.loads(p.read_text()), f"content {p.name}")

for name in ["montecarlo.json", "rl.json", "scorecard.json", "anomalies.json", "assumptions.json", "forecast.json", "models/model_card.json"]:
    p = OUT / name
    if p.exists():
        check_doc(name.split("/")[-1], json.loads(p.read_text()))

db = OUT / "greencampus.db"
if db.exists():
    con = sqlite3.connect(db)
    tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    for t in ["zones", "devices", "readings", "ground_truth", "anomalies", "decisions"]:
        if t not in tables:
            errors.append(f"greencampus.db: missing table {t}")
    con.close()

if errors:
    print("CONTRACT CHECK FAILED")
    for e in errors:
        print(" -", e)
    sys.exit(1)
print("contracts OK")
