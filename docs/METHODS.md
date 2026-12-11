# Methods — GreenCampus Night Warden (Data pipeline)

*Owner: Sohan (`data_engine/`). For judges: how the numbers on the dashboard are produced,
and where they stop being trustworthy.*

## 1. Baseline — "what should this zone be using right now?"

One `HistGradientBoostingRegressor` per metric (energy, water), trained on 6 weeks of
15-minute readings across all 7 metered zones (`models/baseline.py`). Features: scheduled,
occupied, raw occupancy, a one-hot zone id, hour as sin/cos, day-of-week as sin/cos, a
one-hot day type (weekday/saturday/sunday/holiday/exam), outdoor temperature, and an
occupied-and-hot cooling-load term. A per-(zone, metric, day-class, hour, active) median is
kept as a fallback for any metric the GBR can't be trained for.

Per-zone validation (weeks 7-8, never seen in training) against the G14 guideline
(`|NMBE| <= 10%`, `CV(RMSE) <= 30%`): 6 of 10 zone x metric series pass both. The three that
don't are explainable, not silently wrong: AUDI energy (CV-RMSE 0.93) has a highly bimodal
load — empty hall vs. a full event with stage/sound/AC all on — that a single smooth
regression doesn't fit tightly; WASH energy/water and STAFF water have small absolute
denominators (median use is low), so the same absolute error reads as a large percentage.

## 2. Robust z-score + persistence — "is this interval actually unusual?"

Median Absolute Deviation (MAD) z-score on the baseline's residual, grouped by
(zone, metric, active), computed only from the validation weeks so the threshold isn't
calibrated against the same data the GBR was fit on (`models/robust.py`). Threshold 3.5;
a single spike above 10.5 (3x the threshold) bypasses persistence and flags immediately.
Otherwise a reading must stay flagged for `k` consecutive intervals before it counts as an
alert — `k=2` for energy, `k=4` overnight / `k=2` daytime for water — so one noisy 15-minute
reading can't raise an alert on its own.

## 3. Isolation Forest — confidence upgrade, never the trigger

Isolation Forest never raises an alert by itself; it only upgrades an already-flagged
reading's confidence from "review" to "high" (`models/iforest.py`). It's a **novelty**
detector: trained only on intervals robust-z did *not* flag (i.e. normal behaviour), so it
can't just memorize the same anomalies it's meant to independently confirm. Features are
scale-free (actual value / the zone's own typical occupied-hours level, hour as sin/cos,
active, occupancy, day type) — robust_z and the residual are deliberately excluded, or the
forest would just rediscover the z-score boundary instead of forming an independent view.
200 trees, each fit on the full clean training set (not a 256-row subsample — small enough
data that the default subsample is pure noise near the boundary), flag threshold = the
2% contamination quantile of the forest's own score distribution on that clean set.

Validated against ground truth: **0 false "high" confidences on any of the 216 genuine
(legitimately-booked) readings in the validation window.** Hit rate among already-flagged
rows, by scenario: phantom_load 1.00, empty_but_powered 1.00, overflow 1.00, night_leak 0.00,
drift 0.00. The zeroes are by design, not a miss: night_leak and drift aren't magnitude-shaped
the way a phantom load or empty-but-powered reading is (a slow tap drip and a slowly-drifting
AC compressor don't look like an outlier in a single interval's actual-vs-expected ratio),
so Isolation Forest has nothing distinctive to confirm for them and those two scenarios stay
at "review" confidence by design — persistence/CUSUM carry them instead.

## 4. CUSUM — slow drift, not a spike

A classic CUSUM (`k=0.5`, `h=5.0`) on each zone/metric's daily residual sum, for faults too
gradual to ever trip a single-interval z-score (e.g. a compressor losing efficiency a little
every day). Two corrections to a naive CUSUM: (a) on a day the zone is closed or never
scheduled, `S` is carried forward unchanged instead of being reset to 0 — a closed day isn't
evidence of "no drift," it's an absence of evidence; (b) intervals robust-z already flagged
are excluded from the daily sum, so CUSUM reacts to an *elevated baseline*, not to the same
spikes persistence already caught. CUSUM emits at most one `drift` alert per zone x metric x
day (the day's earliest qualifying interval), not one per interval.

## 5. Labels (never read from ground truth)

- **phantom_load**: unoccupied energy use *below* half the zone's own typical occupied-hours
  level — a small leftover/standby draw (monitors on standby, chargers).
- **empty_but_powered**: unoccupied energy use *at or above* half that level — something that
  would normally only run with people there, left running (an AC bank, a projector + screen).
- **night_leak**: a water reading, 00:00-04:59, persisting >= 4 intervals.
- **overflow**: a water reading > 4x expected.
- **drift**: the CUSUM overlay (section 4).
- **unusual**: flagged but fits none of the above.

The 50% threshold between phantom_load and empty_but_powered is computed from the *training
baseline's* robust stats (each zone's own occupied-hours median), never from ground truth —
changing a scenario's underlying device power (e.g. LAB's S1 standby load) is a simulator
change, not a threshold tuned to match an answer key.

## 6. Measured vs. estimated savings (IPMVP-style)

Two numbers that look similar but mean different things, and the dashboard must not blur them:

- **Measured**: `sum(actual - expected)` over intervals the detector actually flagged, in the
  historical/validation window — this already happened, it's a fact about the data, no
  sampling involved.
- **Estimated**: `analytics/montecarlo.savings_range(anomaly)` — a forward-looking projection
  of what *fixing* a flagged incident would be worth, Monte Carlo sampling (10,000 draws,
  seed 42) over the uncertain quantities below, reported as P10/P50/P90 in kWh, L and INR,
  explicitly labelled `"kind": "estimated"` vs. `"kind": "measured"`.

This mirrors IPMVP's own insistence on separating a measured baseline from an adjusted/
estimated savings claim — the two are never added together or shown without their label.

## 7. Monte Carlo assumptions (`config/school.yaml`, `assumptions` key)

All sampled as independent Uniform(lo, hi) ranges, never as point values, and every one is
listed in `data_engine/out/assumptions.json`:

| assumption | range | basis |
|---|---|---|
| tariff (INR/kWh) | 6.75 - 7.80 | KERC LT-2 educational tariff, team estimate |
| water cost (INR/kL) | 40 - 60 | Bengaluru municipal water, team estimate |
| emission factor | 0.727 kg CO2/kWh (fixed) | CEA CO2 Baseline Database v20 |
| fix rate | 70% - 100% | share of a caught issue's waste actually eliminated once flagged |
| days until fixed | 0-1 (overflow) to 5-14 (drift) | how long an unresolved issue keeps wasting, by label |
| recurrences/year | 1-3 (drift) to 20-40 (phantom_load) | how often this kind of issue recurs |

`simulate_semesters(n=1000, seed=42)` runs three policies — `no_action`, `threshold_only`
(median baseline), `ai_warden_assisted` (full detector) — over a 16-week semester and reports
the INR-wasted distribution for each. Current run: `no_action` P50 ~INR 10,768 (P10 8,673 /
P90 13,368) vs. `ai_warden_assisted` P50 ~INR 1,766 (P10 1,422 / P90 2,192) —
`p_ai_beats_status_quo = 1.0` across all 1,000 paired draws (same sampled tariff/noise per
draw, so this is a genuine paired comparison, not two independent distributions that happen
not to overlap).

## 8. RL ghost warden (`analytics/rl_agent.py`)

Tabular Q-learning trained **on the real game `World`**, not a toy model of it — the same
`World`/`random_night(seed)` the actual game uses. The warden never sees where a fault is
(the World deliberately never exposes that); it only sees its own position, the clock, and
the Detector's own live per-zone confidence, exactly like a human player's dashboard would.

- **State**: (warden's zone, each zone's confidence bucketed none/review/high, a
  time-of-night bucket).
- **Actions**: walk one corridor-step toward a zone, inspect (look, don't act), fix (act on
  the most power/flow-hungry currently-on device in the warden's own zone, using the
  Detector's own label -> action heuristic, e.g. phantom_load -> switch_off).
- **Reward**: the INR effect of a fix (positive for a genuine save, negative for a false
  alarm or a wrong call) minus a per-step walking cost while moving.
- **Hyperparameters**: alpha=0.1, gamma=0.97, epsilon 1.0 -> 0.05 (linear).
- Trained on seeds 0-1999 (cycled if more episodes are needed), stopped once the rolling
  500-episode mean reward changes by less than 1% across 2000 episodes, capped at 30,000
  episodes either way. Evaluated on **held-out** seeds 5000-5199, never seen in training,
  against a random rookie and a greedy nearest-highest-alert player.
- Converged at **27,432 episodes** (under the 30,000 cap). Held-out (seeds 5000-5199) average
  reward / INR saved / points:

  | policy | avg reward | avg INR saved | avg points |
  |---|---|---|---|
  | random (rookie) | 273.8 | 245.0 | 0.73 |
  | **greedy_threshold** | **2425.1** | **1411.9** | **2.26** |
  | q_learning | 2441.2 | 1400.1 | 2.24 |

  Reported honestly, no tuning toward either baseline: Q-learning clears the random rookie by
  >8x; against the hand-crafted greedy policy the two are essentially tied (reward within 1%,
  INR saved within 1%), with greedy a hair ahead on INR saved and points. A hand-crafted "walk
  to the worst alert, fix it" policy is a strong baseline in this game, and 27k episodes of
  tabular Q-learning over a fairly coarse state space lands right alongside it rather than
  clearly beating it. (An earlier version of this table, from before a cross-metric caching
  bug in the training speedup was found and fixed -- see the `fix batch-scoring fast path`
  commit -- showed greedy's score drifting across the speedup, which it never should for a
  fixed non-learning policy; that bug is what the fix and its regression test
  (`tests/test_rl_agent.py`) address. These are the corrected, verified numbers.) See
  `data_engine/out/rl.json` for the full 274-point learning curve (logged every 100 episodes).

## 9. Known limits

- **Drift recall is weak (33%)**: CUSUM's one-alert-per-zone-per-day design means a single
  missed or late detection in a short validation window costs a large fraction of that
  scenario's recall; a longer evaluation window would give a statistically steadier number.
  Drift's recall/precision are computed at **day granularity**, not interval granularity,
  because of that one-alert-per-day design — comparing it directly to the other scenarios'
  interval-level numbers isn't apples-to-apples.
- **RL vs. the greedy heuristic**: a hand-crafted "walk to the worst alert, then fix it"
  policy is a strong baseline in this game (it's basically optimal play minus route
  planning), and 2000-30000 episodes of tabular Q-learning over a fairly coarse state space
  is not guaranteed to beat it — see `rl.json`'s baselines for the current honest result.
- **AUDI's energy baseline (G14 fail, CV-RMSE 0.93)**: the model still produces usable
  expected values, but its confidence interval is wider than the other zones'; an anomaly
  flagged in AUDI deserves a slightly more skeptical read than one in, say, LAB (CV-RMSE
  0.07).
- **The GBR's own validation weeks (7-8) are also where robust z's thresholds and the
  P10/P90 forecast band are calibrated** — all three use the same out-of-sample split so none
  of them is calibrated against data it was trained on, but it is still only two weeks of
  held-out data, not a separate held-out year.
- **Forecast (`analytics/forecast.py`, optional extra)**: the next-24h schedule/occupancy
  input is each zone's own *historical average* at that day-type/hour/minute, not a real
  future booking sheet — a genuinely unusual day (an unplanned event, an extra holiday) won't
  be reflected until it's actually happened once.
