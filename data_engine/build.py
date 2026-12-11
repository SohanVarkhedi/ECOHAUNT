"""`make data` entry point. Owner: Sohan. Builds data_engine/out/greencampus.db (history + ground truth)."""
import json
import sqlite3
import sys

import yaml

from . import CONFIG, CONTRACTS, DB_PATH, OUT


def create_schema(con):
    con.executescript((CONTRACTS / "schema.sql").read_text())


def load_school(con):
    cfg = yaml.safe_load(CONFIG.read_text())
    for z in cfg["zones"]:
        m = z["map"]
        con.execute("insert or replace into zones values (?,?,?,?,?,?,?)",
                    (z["zone_id"], z["name"], ",".join(z["metrics"]), m["x"], m["y"], m["w"], m["h"]))
        for d in z["devices"]:
            con.execute("insert or replace into devices values (?,?,?,?,?,?,?)",
                        (d["device_id"], z["zone_id"], d["kind"], d["label"], d["rated_kw"], d["rated_lpm"], int(d["always_on"])))


def export_zones():
    """Rewrite contracts/fixtures/zones.json from school.yaml (do this in a contract-change PR)."""
    cfg = yaml.safe_load(CONFIG.read_text())
    zones = [{"zone_id": z["zone_id"], "name": z["name"], "metrics": z["metrics"], "map": z["map"],
              "devices": z["devices"]} for z in cfg["zones"]]
    (CONTRACTS / "fixtures" / "zones.json").write_text(json.dumps(zones, indent=2))


def main():
    if "--export-zones" in sys.argv:
        export_zones(); return
    OUT.mkdir(exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    create_schema(con)
    load_school(con)
    try:
        from .simulate import generate_history
        n = generate_history(con)
        print(f"readings: {n}")
    except NotImplementedError as e:
        print(f"[todo] {e}; DB has schema + zones + devices only")
    con.commit(); con.close()
    print(f"built {DB_PATH}")


if __name__ == "__main__":
    main()
