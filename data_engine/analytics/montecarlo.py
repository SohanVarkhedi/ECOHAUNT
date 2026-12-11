"""analytics.montecarlo. Owner: Sohan. Contract: CONTRACTS.md sections 3 and 6.

run()           -> writes data_engine/out/montecarlo.json (1,000 semesters x 3 policies)
savings_range() -> P10/P50/P90 savings for one recommendation (Backend calls this)
"""


def savings_range(kwh_per_event, l_per_event, events_per_year, fix_effectiveness=(0.7, 0.9, 1.0),
                  tariff=(6.75, 7.80), water_cost=(40, 60), n=10000, seed=0) -> dict:
    raise NotImplementedError("Sohan: implement savings_range")


def run() -> None:
    raise NotImplementedError("Sohan: implement analytics.montecarlo.run (see master doc)")


if __name__ == "__main__":
    try:
        run()
    except NotImplementedError as e:
        print(f"[todo] {e}")
