"""History simulator. Owner: Sohan.

TODO (Tier 1, by H4): generate_history() writes 8 weeks of 15-minute readings for every metered zone
into the readings table, plus ground_truth rows for injected scenarios S1-S5 and genuine-use events.

Model (see master doc, Data design):
  value = data_engine.physics.zone_reading(devices, rng)  (shared with the game World)
  device on/off driven by timetable, occupancy (Poisson around class size), bookings, and injected faults.
"""
import sqlite3


def generate_history(con: sqlite3.Connection, weeks: int = 8, seed: int = 7) -> int:
    """Fill readings + ground_truth. Return number of reading rows written."""
    raise NotImplementedError("Sohan: implement generate_history")
