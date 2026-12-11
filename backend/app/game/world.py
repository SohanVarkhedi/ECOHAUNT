"""Game World for one night. Owner: Siddharth. Sohan's RL agent imports this.

Contract: CONTRACTS.md section 3. Readings MUST come from data_engine.physics.zone_reading so the
game looks like the detector's training data.
"""
import json
from pathlib import Path

from .rules import POINTS, judge  # noqa: F401  (used once World is implemented)

LEVELS_DIR = Path(__file__).resolve().parent / "levels"

# Corridor walking distance in game steps between zone doors (fill from the map; symmetric).
ZONE_ORDER = ["CABIN", "PUMP", "AUDI", "WASH", "LAB", "C1A", "C1B", "STAFF"]


def list_levels() -> list[dict]:
    out = []
    for p in sorted(LEVELS_DIR.glob("level*.json")):
        n = json.loads(p.read_text())
        out.append({"level_id": n["level_id"], "n": int(n["level_id"][-1]), "title": n["title"],
                    "blurb": n.get("blurb", ""), "minutes": n.get("minutes", 5)})
    return out


def load_night(level_id: str) -> dict:
    return json.loads((LEVELS_DIR / f"{level_id}.json").read_text())


def random_night(seed: int) -> dict:
    """Level 5: 2-4 random faults + 1-2 genuine traps; same shape as level files; night_id = f"seed{seed}"."""
    raise NotImplementedError("Siddharth: implement random_night")


class World:
    """Deterministic simulation of one night given night["seed"]. STUB until H6."""

    def __init__(self, night: dict):
        self.night = night
        self.step_n = 0

    def step(self) -> dict:
        """-> {"clock","step","day_type","hour","outdoor_temp_c","zones":[{"zone_id","energy_kwh","water_l","occupancy","scheduled"}]}"""
        raise NotImplementedError

    def apply_action(self, device_id: str, action: str) -> dict:
        raise NotImplementedError

    def devices(self) -> list[dict]:
        raise NotImplementedError

    def score(self) -> dict:
        raise NotImplementedError

    def report(self) -> dict:
        raise NotImplementedError

    def distance(self, zone_a: str, zone_b: str) -> int:
        """Walking steps between two zones (simple corridor model; refine from the map)."""
        return abs(ZONE_ORDER.index(zone_a) - ZONE_ORDER.index(zone_b))
