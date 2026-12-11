"""Sohan's tests for the history simulator (S1-S5 + genuine ground truth)."""
import sqlite3

import yaml

from data_engine import CONFIG, CONTRACTS
from data_engine.simulate import generate_history


def _fresh_db():
    con = sqlite3.connect(":memory:")
    con.executescript((CONTRACTS / "schema.sql").read_text())
    cfg = yaml.safe_load(CONFIG.read_text())
    for z in cfg["zones"]:
        m = z["map"]
        con.execute("insert or replace into zones values (?,?,?,?,?,?,?)",
                    (z["zone_id"], z["name"], ",".join(z["metrics"]), m["x"], m["y"], m["w"], m["h"]))
        for d in z["devices"]:
            con.execute("insert or replace into devices values (?,?,?,?,?,?,?)",
                        (d["device_id"], z["zone_id"], d["kind"], d["label"], d["rated_kw"], d["rated_lpm"],
                         int(d["always_on"])))
    return con


def _metered_pairs():
    cfg = yaml.safe_load(CONFIG.read_text())
    return [(z["zone_id"], m) for z in cfg["zones"] for m in z["metrics"]]


def test_row_count():
    con = _fresh_db()
    n = generate_history(con, weeks=8, seed=7)
    assert n == 8 * 7 * 96 * len(_metered_pairs())
    assert con.execute("select count(*) from readings").fetchone()[0] == n


def test_every_scenario_has_ground_truth():
    con = _fresh_db()
    generate_history(con, weeks=8, seed=7)
    scenarios = {r[0] for r in con.execute("select distinct scenario from ground_truth")}
    assert {"phantom_load", "night_leak", "empty_but_powered", "drift", "overflow", "genuine"} <= scenarios


def test_no_negative_values():
    con = _fresh_db()
    generate_history(con, weeks=8, seed=7)
    bad = con.execute("select count(*) from readings where value < 0").fetchone()[0]
    assert bad == 0


def test_seed_determinism():
    con1 = _fresh_db()
    generate_history(con1, weeks=2, seed=7)
    sum1 = con1.execute("select sum(value) from readings").fetchone()[0]

    con2 = _fresh_db()
    generate_history(con2, weeks=2, seed=7)
    sum2 = con2.execute("select sum(value) from readings").fetchone()[0]
    assert sum1 == sum2

    con3 = _fresh_db()
    generate_history(con3, weeks=2, seed=99)
    sum3 = con3.execute("select sum(value) from readings").fetchone()[0]
    assert sum3 != sum1


def test_s1_phantom_load_raises_lab_energy():
    con = _fresh_db()
    generate_history(con, weeks=8, seed=7)
    phantom_avg = con.execute(
        "select avg(r.value) from readings r join ground_truth g "
        "on r.ts=g.ts and r.zone_id=g.zone_id and r.metric=g.metric "
        "where g.scenario='phantom_load'"
    ).fetchone()[0]
    normal_avg = con.execute(
        "select avg(r.value) from readings r "
        "left join ground_truth g on r.ts=g.ts and r.zone_id=g.zone_id and r.metric=g.metric "
        "where r.zone_id='LAB' and r.metric='energy' and r.hour in (0,1,2,3) "
        "and r.day_type in ('saturday','sunday') and g.scenario is null"
    ).fetchone()[0]
    assert phantom_avg > normal_avg
