"""SQLite read/write helpers over data_engine/out/greencampus.db. Owner: Siddharth.

Contract: contracts/schema.sql.
NEVER read the ground_truth table in this module.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from .config import DB_PATH, OUT


def _connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    if not Path(db_path).exists():
        raise FileNotFoundError(db_path)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    return con


def get_zones(db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    """Return zones with nested map rectangle and devices list (matches zones.json)."""
    with _connect(db_path) as con:
        z_rows = con.execute(
            "SELECT zone_id, name, metrics, map_x, map_y, map_w, map_h FROM zones"
        ).fetchall()
        d_rows = con.execute(
            "SELECT device_id, zone_id, kind, label, rated_kw, rated_lpm, always_on FROM devices"
        ).fetchall()

    devices_by_zone: dict[str, list[dict[str, Any]]] = {}
    for d in d_rows:
        devices_by_zone.setdefault(d["zone_id"], []).append(
            {
                "device_id": d["device_id"],
                "kind": d["kind"],
                "label": d["label"],
                "rated_kw": float(d["rated_kw"]),
                "rated_lpm": float(d["rated_lpm"]),
                "always_on": bool(d["always_on"]),
            }
        )

    out: list[dict[str, Any]] = []
    for z in z_rows:
        metrics = [m.strip() for m in (z["metrics"] or "").split(",") if m.strip()]
        out.append(
            {
                "zone_id": z["zone_id"],
                "name": z["name"],
                "metrics": metrics,
                "map": {
                    "x": int(z["map_x"] or 0),
                    "y": int(z["map_y"] or 0),
                    "w": int(z["map_w"] or 0),
                    "h": int(z["map_h"] or 0),
                },
                "devices": devices_by_zone.get(z["zone_id"], []),
            }
        )
    return out


def get_readings_df(
    zone_id: str,
    metric: str,
    start: str | None = None,
    end: str | None = None,
    db_path: Path = DB_PATH,
) -> pd.DataFrame:
    """Read raw readings for a zone x metric into a DataFrame for Detector.score_frame."""
    clauses = ["zone_id = ?", "metric = ?"]
    params: list[Any] = [zone_id, metric]
    if start:
        clauses.append("ts >= ?")
        params.append(start)
    if end:
        clauses.append("ts <= ?")
        params.append(end)

    sql = (
        "SELECT ts, zone_id, metric, value, occupancy, occupied, scheduled, "
        "day_type, hour, outdoor_temp_c "
        f"FROM readings WHERE {' AND '.join(clauses)} ORDER BY ts ASC"
    )
    with _connect(db_path) as con:
        df = pd.read_sql_query(sql, con, params=params)
    return df


def get_anomaly_map(
    zone_id: str,
    metric: str,
    db_path: Path = DB_PATH,
) -> dict[str, str]:
    """Return {ts: anomaly_id} for a zone x metric."""
    with _connect(db_path) as con:
        rows = con.execute(
            "SELECT ts, anomaly_id FROM anomalies WHERE zone_id = ? AND metric = ?",
            (zone_id, metric),
        ).fetchall()
    return {r["ts"]: r["anomaly_id"] for r in rows}


def get_anomalies(
    zone_id: str | None = None,
    since: str | None = None,
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    """Return anomalies newest first (matches anomalies.json)."""
    clauses: list[str] = []
    params: list[Any] = []
    if zone_id:
        clauses.append("zone_id = ?")
        params.append(zone_id)
    if since:
        clauses.append("ts >= ?")
        params.append(since)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = (
        "SELECT anomaly_id, ts, zone_id, metric, actual, expected, robust_z, "
        "iforest, confidence, label, explanation, acknowledged "
        f"FROM anomalies {where} ORDER BY ts DESC, anomaly_id DESC"
    )
    with _connect(db_path) as con:
        rows = con.execute(sql, params).fetchall()

    return [
        {
            "anomaly_id": r["anomaly_id"],
            "ts": r["ts"],
            "zone_id": r["zone_id"],
            "metric": r["metric"],
            "actual": float(r["actual"]),
            "expected": float(r["expected"]),
            "robust_z": float(r["robust_z"]),
            "iforest": bool(r["iforest"]),
            "confidence": r["confidence"],
            "label": r["label"],
            "explanation": r["explanation"],
            "acknowledged": bool(r["acknowledged"]),
        }
        for r in rows
    ]


def upsert_anomalies(rows: list[dict[str, Any]], db_path: Path = DB_PATH) -> int:
    """Write anomalies into the anomalies table (only used when Sohan's make eval hasn't run)."""
    if not rows:
        return 0
    with _connect(db_path) as con:
        con.executemany(
            """
            INSERT OR REPLACE INTO anomalies
            (anomaly_id, ts, zone_id, metric, actual, expected, robust_z,
             iforest, confidence, label, explanation, acknowledged)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["anomaly_id"],
                    r["ts"],
                    r["zone_id"],
                    r["metric"],
                    float(r["actual"]),
                    float(r["expected"]),
                    float(r["robust_z"]),
                    1 if r.get("iforest") else 0,
                    r["confidence"],
                    r["label"],
                    r["explanation"],
                    1 if r.get("acknowledged") else 0,
                )
                for r in rows
            ],
        )
        con.commit()
    return len(rows)


def insert_decision(decision: dict[str, Any], db_path: Path | None = None) -> bool:
    """Insert one player action row into decisions. Returns False if DB does not exist yet."""
    path = db_path or DB_PATH
    if not Path(path).exists():
        return False
    with _connect(path) as con:
        con.execute(
            """
            INSERT INTO decisions
            (session_id, player, mode, night_id, clock, zone_id, device_id,
             action, result, points, kwh_saved, l_saved, inr_saved)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                decision["session_id"],
                decision["player"],
                decision["mode"],
                decision["night_id"],
                decision["clock"],
                decision["zone_id"],
                decision["device_id"],
                decision["action"],
                decision["result"],
                float(decision["points"]),
                float(decision.get("kwh_saved", 0.0)),
                float(decision.get("l_saved", 0.0)),
                float(decision.get("inr_saved", 0.0)),
            ),
        )
        con.commit()
    return True


def get_leaderboard(
    night_id: str | None = None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Aggregate scored decisions per session/player for /api/leaderboard."""
    path = db_path or DB_PATH
    clauses = ["(points != 0 OR inr_saved != 0)"]
    params: list[Any] = []
    if night_id:
        clauses.append("night_id = ?")
        params.append(night_id)
    where = f"WHERE {' AND '.join(clauses)}"
    sql = (
        "SELECT player, mode, ROUND(SUM(points), 2) AS points, "
        "ROUND(SUM(inr_saved), 2) AS inr_saved "
        f"FROM decisions {where} "
        "GROUP BY session_id, player, mode "
        "ORDER BY points DESC, inr_saved DESC LIMIT 20"
    )
    with _connect(path) as con:
        rows = con.execute(sql, params).fetchall()
    return [
        {
            "player": r["player"],
            "points": float(r["points"]),
            "inr_saved": float(r["inr_saved"]),
            "mode": r["mode"],
        }
        for r in rows
    ]


def get_latest_day_readings(db_path: Path = DB_PATH) -> tuple[str, pd.DataFrame]:
    """Return (latest_ts, DataFrame of readings on that latest calendar date)."""
    with _connect(db_path) as con:
        row = con.execute("SELECT MAX(ts) AS max_ts FROM readings").fetchone()
        if not row or not row["max_ts"]:
            return "", pd.DataFrame()
        max_ts = str(row["max_ts"])
        day_prefix = max_ts[:10]
        df = pd.read_sql_query(
            "SELECT ts, zone_id, metric, value, occupancy, occupied, scheduled, "
            "day_type, hour, outdoor_temp_c "
            "FROM readings WHERE ts LIKE ? ORDER BY ts ASC",
            con,
            params=[f"{day_prefix}%"],
        )
    return max_ts, df


def _normalize_incident(row: dict[str, Any]) -> dict[str, Any]:
    """Normalize either an incident dict (anomalies.json v1.4) or a legacy SQLite row into one shape."""
    start = str(row.get("start") or row.get("ts") or "")
    end = str(row.get("end") or start)
    actual_total = float(row["actual_total"] if "actual_total" in row else row.get("actual", 0.0))
    expected_total = float(row["expected_total"] if "expected_total" in row else row.get("expected", 0.0))
    excess = float(row["excess"]) if "excess" in row else round(max(0.0, actual_total - expected_total), 4)
    robust_z_max = float(row["robust_z_max"] if "robust_z_max" in row else row.get("robust_z", 0.0))
    n_intervals = int(row.get("n_intervals", 1))
    return {
        "anomaly_id": str(row["anomaly_id"]),
        "zone_id": str(row["zone_id"]),
        "metric": str(row["metric"]),
        "label": str(row.get("label") or "unusual"),
        "start": start,
        "end": end,
        "n_intervals": n_intervals,
        "actual_total": round(actual_total, 4),
        "expected_total": round(expected_total, 4),
        "excess": round(excess, 4),
        "robust_z_max": round(robust_z_max, 4),
        "iforest": bool(row.get("iforest", False)),
        "confidence": str(row.get("confidence") or "review"),
        "explanation": str(row.get("explanation") or ""),
        "acknowledged": bool(row.get("acknowledged", False)),
        # Backward-compatible aliases
        "ts": start,
        "actual": round(actual_total, 4),
        "expected": round(expected_total, 4),
        "robust_z": round(robust_z_max, 4),
    }


def load_anomalies(
    zone_id: str | None = None,
    since: str | None = None,
    db_path: Path | None = None,
    out_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Load anomaly incidents from SQLite anomalies table if populated, else data_engine/out/anomalies.json.

    Raises FileNotFoundError only when neither DB nor anomalies.json exists.
    """
    path = db_path or DB_PATH
    out = out_dir or OUT
    json_path = out / "anomalies.json"

    db_exists = Path(path).exists()
    if db_exists:
        rows = get_anomalies(zone_id=zone_id, since=since, db_path=path)
        if rows:
            return [_normalize_incident(r) for r in rows]
        # If the anomalies table itself has any rows (just none matching this filter), return [].
        with _connect(path) as con:
            total = con.execute("SELECT COUNT(*) FROM anomalies").fetchone()[0]
        if total > 0:
            return []

    if json_path.exists():
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        rows = [_normalize_incident(r) for r in raw]
        if zone_id:
            rows = [r for r in rows if r["zone_id"] == zone_id]
        if since:
            rows = [r for r in rows if r["end"] >= since]
        rows.sort(key=lambda r: (r["start"], r["end"], r["anomaly_id"]), reverse=True)
        return rows

    if db_exists:
        return []
    raise FileNotFoundError(f"neither {path} nor {json_path} exists")


def load_anomaly_intervals(
    zone_id: str,
    metric: str,
    db_path: Path | None = None,
    out_dir: Path | None = None,
) -> list[tuple[str, str, str]]:
    """Return sorted [(start, end, anomaly_id), ...] for a zone x metric."""
    try:
        rows = load_anomalies(zone_id=zone_id, db_path=db_path, out_dir=out_dir)
    except FileNotFoundError:
        return []
    intervals = [
        (r["start"], r["end"], r["anomaly_id"])
        for r in rows
        if r["metric"] == metric
    ]
    intervals.sort(key=lambda item: item[0])
    return intervals


def load_anomaly_map(
    zone_id: str,
    metric: str,
    db_path: Path | None = None,
    out_dir: Path | None = None,
) -> dict[str, str]:
    """Return {start_ts: anomaly_id} from DB anomalies table or data_engine/out/anomalies.json."""
    return {start: aid for start, _end, aid in load_anomaly_intervals(zone_id, metric, db_path=db_path, out_dir=out_dir)}


def get_warden_savings_total(db_path: Path = DB_PATH) -> float:
    """Return total INR saved by wardens across recorded decisions."""
    if not Path(db_path).exists():
        return 0.0
    with _connect(db_path) as con:
        row = con.execute("SELECT COALESCE(SUM(inr_saved), 0.0) AS total FROM decisions").fetchone()
    return float(row["total"]) if row else 0.0


def get_best_session_run(
    night_id: str,
    mode: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Return the best recorded session run (points, kwh_saved, l_saved, inr_saved) for night_id (and optional mode)."""
    path = db_path or DB_PATH
    if not Path(path).exists():
        return None
    if mode is not None:
        where = "WHERE night_id = ? AND mode = ?"
        params: tuple[Any, ...] = (night_id, mode)
    else:
        where = "WHERE night_id = ?"
        params = (night_id,)
    sql = (
        "SELECT session_id, player, mode, "
        "ROUND(SUM(points), 2) AS points, "
        "ROUND(SUM(kwh_saved), 2) AS kwh_saved, "
        "ROUND(SUM(l_saved), 1) AS l_saved, "
        "ROUND(SUM(inr_saved), 2) AS inr_saved "
        "FROM decisions "
        f"{where} "
        "GROUP BY session_id, player, mode "
        "ORDER BY points DESC, inr_saved DESC LIMIT 1"
    )
    with _connect(path) as con:
        row = con.execute(sql, params).fetchone()
    if not row:
        return None
    return {
        "session_id": row["session_id"],
        "player": row["player"],
        "mode": row["mode"],
        "points": float(row["points"]),
        "kwh_saved": float(row["kwh_saved"]),
        "l_saved": float(row["l_saved"]),
        "inr_saved": float(row["inr_saved"]),
    }


def clear_decisions(db_path: Path | None = None) -> int:
    """Delete all rows from the decisions table (leaderboard + recorded human runs). Returns rows deleted."""
    path = db_path or DB_PATH
    if not Path(path).exists():
        return 0
    with _connect(path) as con:
        cur = con.execute("DELETE FROM decisions")
        deleted = cur.rowcount if cur.rowcount is not None else 0
        con.commit()
    return int(deleted)
