"""models.baseline. Owner: Sohan. See the models plan doc, Methods section.

Median baseline: expected = median(value) over the training weeks, grouped by
(zone_id, metric, day_class, hour, occupied). day_class collapses day_type into
"working" (weekday, exam), "saturday", "closed" (sunday, holiday). When a group has
no training rows, fall back: drop occupied, then drop day_class too.
"""
import json

import pandas as pd

from .. import MODELS

WORKING_DAY_TYPES = {"weekday", "exam"}


def day_class(day_type: str) -> str:
    if day_type in WORKING_DAY_TYPES:
        return "working"
    if day_type == "saturday":
        return "saturday"
    return "closed"  # sunday, holiday


def fit(df: pd.DataFrame) -> dict:
    """df: training rows with zone_id, metric, value, occupied, day_type, hour.
    Returns the three fallback-level median tables, each a list of records."""
    d = df.copy()
    d["day_class"] = d["day_type"].map(day_class)
    d["occupied"] = d["occupied"].astype(int)

    full = (d.groupby(["zone_id", "metric", "day_class", "hour", "occupied"])["value"]
            .median().reset_index().rename(columns={"value": "expected"}))
    drop_occupied = (d.groupby(["zone_id", "metric", "day_class", "hour"])["value"]
                      .median().reset_index().rename(columns={"value": "expected"}))
    drop_day_class = (d.groupby(["zone_id", "metric", "hour"])["value"]
                       .median().reset_index().rename(columns={"value": "expected"}))
    return {
        "full": full.to_dict(orient="records"),
        "drop_occupied": drop_occupied.to_dict(orient="records"),
        "drop_day_class": drop_day_class.to_dict(orient="records"),
    }


def save(data: dict, path=MODELS) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "baseline_median.json").write_text(json.dumps(data))


def load(path=MODELS) -> dict:
    return json.loads((path / "baseline_median.json").read_text())


def build_index(data: dict) -> dict:
    """Plain-dict lookups for the live stream (one row at a time)."""
    full = {(r["zone_id"], r["metric"], r["day_class"], r["hour"], r["occupied"]): r["expected"]
            for r in data["full"]}
    drop_occupied = {(r["zone_id"], r["metric"], r["day_class"], r["hour"]): r["expected"]
                      for r in data["drop_occupied"]}
    drop_day_class = {(r["zone_id"], r["metric"], r["hour"]): r["expected"]
                       for r in data["drop_day_class"]}
    return {"full": full, "drop_occupied": drop_occupied, "drop_day_class": drop_day_class}


def predict_one(index: dict, zone_id: str, metric: str, day_type: str, hour: int, occupied: int) -> float:
    dc = day_class(day_type)
    key = (zone_id, metric, dc, hour, int(occupied))
    if key in index["full"]:
        return index["full"][key]
    key2 = (zone_id, metric, dc, hour)
    if key2 in index["drop_occupied"]:
        return index["drop_occupied"][key2]
    key3 = (zone_id, metric, hour)
    return index["drop_day_class"].get(key3, 0.0)


def predict(df: pd.DataFrame, data: dict) -> pd.Series:
    """Vectorized form of predict_one, for batch scoring."""
    d = df.copy()
    d["day_class"] = d["day_type"].map(day_class)
    d["occupied"] = d["occupied"].astype(int)

    full = pd.DataFrame(data["full"])
    drop_occupied = pd.DataFrame(data["drop_occupied"]).rename(columns={"expected": "expected_do"})
    drop_day_class = pd.DataFrame(data["drop_day_class"]).rename(columns={"expected": "expected_dd"})

    m = d.merge(full, on=["zone_id", "metric", "day_class", "hour", "occupied"], how="left")
    m = m.merge(drop_occupied, on=["zone_id", "metric", "day_class", "hour"], how="left")
    m = m.merge(drop_day_class, on=["zone_id", "metric", "hour"], how="left")
    expected = m["expected"].fillna(m["expected_do"]).fillna(m["expected_dd"]).fillna(0.0)
    expected.index = df.index
    return expected
