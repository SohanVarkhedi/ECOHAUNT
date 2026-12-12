# Contracts

Everything that crosses a folder boundary is defined here. **Change this file only through a
`contract-change` PR approved by both other teammates.** Examples of every shape live in
`contracts/fixtures/`, and `make check` verifies them.

Version: `1.6` (bump the minor number on every contract change and note it at the bottom).

---

## 1. Shared vocabulary (use these exact strings)

### Zones (`zone_id`)

| zone_id | Name | Metrics | Notes |
| --- | --- | --- | --- |
| `LAB` | Computer lab | energy | Server rack is always-on |
| `C1A` | Classroom 1A | energy | Old AC that drifts |
| `C1B` | Classroom 1B | energy | |
| `STAFF` | Staffroom | energy, water | Fridge is always-on; water cooler |
| `AUDI` | Auditorium | energy | Bookings |
| `WASH` | Washrooms | energy, water | Geyser; cisterns and taps |
| `PUMP` | Pump room | energy, water | Pump motor; tank inflow |
| `CABIN` | Security cabin | none | Player start, no meter |

### Metrics and units

| metric | unit | Meaning |
| --- | --- | --- |
| `energy` | `kWh` | Energy used in the 15-minute interval |
| `water` | `L` | Litres used in the 15-minute interval |

### Device kinds (`kind`)

`tube_light`, `fan`, `ac`, `pc_bank`, `projector`, `server`, `smart_board`, `water_cooler`,
`fridge`, `microwave`, `stage_light`, `sound_system`, `geyser`, `cistern`, `tap`, `pump`.

Device ids are `<ZONE>-<KIND>-<n>`, e.g. `LAB-AC-1`, `WASH-CISTERN-2`. The full list is
`contracts/fixtures/zones.json`; Sohan owns the real list in `data_engine/config/school.yaml`
and must keep the fixture in sync.

### Scenario labels (`label` on anomalies, `scenario` on events)

| label | Meaning |
| --- | --- |
| `phantom_load` | Energy use with nobody present, outside scheduled hours |
| `empty_but_powered` | Energy use with nobody present, inside scheduled hours (e.g. hall after event) |
| `night_leak` | Sustained water flow 00:00–05:00 |
| `overflow` | Short water spike > 4× expected |
| `drift` | Slow rise over days (CUSUM) |
| `unusual` | Anything else flagged |
| `genuine` | Used only on night-script events: legitimate use that should be left on |

### Player actions (`action`)

`switch_off`, `set_timer`, `report_maintenance`, `leave_on`

### Outcomes (`result`) and points

| result | points | When |
| --- | --- | --- |
| `fixed_right` | 1.0 | Action is the event's `best_action` |
| `partial_fix` | 0.6 | Action is in the event's `ok_actions` |
| `false_alarm` | 0.4 | Anything except `leave_on` on a `genuine` event, or acting on a device with no event |
| `missed` | 0.0 | Event still active at end of night |

A wrong action on a real fault (not best, not ok, not leave_on) scores `partial_fix` only if it reduces waste, else 0.

### Clue objects (`clue.object` in night scripts; Frontend draws a prop with this id)

`notice_board` (corridor timetable), `booking_sheet_audi` (auditorium door), `server_sticker` (lab rack),
`cleaning_rota` (washroom door), `pump_schedule` (pump room wall), `fridge_note` (staffroom).

### Confidence

`high` = both detector layers agree; `review` = only one layer flags.

### Time

- History timestamps: ISO local time without timezone, `YYYY-MM-DDTHH:MM` (IST assumed everywhere).
- Game clock: `HH:MM` strings from `18:00` to `06:00`, steps of 15 minutes, `step` 0–48.

---

## 2. Database: `data_engine/out/greencampus.db` (SQLite)

Built by Sohan (`make data`). Sohan's `make eval` and Siddharth's server write `anomalies`; Siddharth writes `decisions`.
Exact DDL: `contracts/schema.sql`.

---

## 3. Python interfaces between Sohan (data_engine/) and Siddharth (backend/)

Agreed in hour 1 (v1.1). Both write stubs with these exact signatures first.

### Sohan → Siddharth: the Detector and savings ranges

```python
from data_engine.models.detector import Detector
det = Detector.load()                 # reads data_engine/out/models/*; median-only fallback if GBR files are missing
det.version -> str

det.score_frame(df) -> pd.DataFrame   # history. in: readings rows (ts, zone_id, metric, value, occupancy, occupied,
                                      # scheduled, day_type, hour, outdoor_temp_c)
                                      # out: + expected, residual, robust_z, z_flag, iforest_flag, iforest_score,
                                      #       flag, confidence ("high"|"review"|None), label (or None)

stream = det.stream()                 # live game night; keeps persistence + CUSUM state per zone x metric
stream.update(zone_id, metric, value, ctx) -> dict
#   ctx = {"hour", "day_type", "occupancy", "scheduled", "outdoor_temp_c", "clock"}
#   -> {"expected", "residual", "robust_z", "iforest", "flag", "new_alert", "confidence", "label"}
#   new_alert is True only on the step a flag first turns on

from data_engine.analytics.montecarlo import savings_range, measured_savings
savings_range(anomaly, n=10000, seed=42)
#   anomaly = {"metric": "energy"|"water", "actual": float, "expected": float, "label": str}
#   sampling ranges read from data_engine/config/school.yaml ("assumptions")
#   -> {"kwh": {"p10","p50","p90"}, "l": {...}, "inr": {...}, "kind": "estimated"}
measured_savings(scored_df)
#   -> {"kwh": float, "l": float, "inr": float, "kind": "measured"}

from data_engine.physics import zone_reading          # the ONE reading formula, used by simulator and World
zone_reading(devices, rng) -> {"energy_kwh", "water_l"}
```

### Siddharth → Sohan: the game World (used by sessions and by Sohan's RL agent)

```python
from backend.app.game.world import World, load_night, random_night, list_levels
night = load_night("level1")          # dict, same shape as contracts/fixtures/night_level1.json
night = random_night(seed=42)         # Level 5, night_id = "seed42"
w = World(night)                      # deterministic given night["seed"]
w.step() -> dict                      # {"clock","step","day_type","hour","outdoor_temp_c",
                                      #  "zones":[{"zone_id","energy_kwh","water_l","occupancy","scheduled"}]}
                                      # raises StopIteration after 06:00
w.apply_action(device_id, action) -> dict   # Outcome (ws_outcome.json without "type")
w.devices() -> list[dict]             # [{device_id, zone_id, kind, on, flow_lpm, kw}]
w.score() -> dict ; w.report() -> dict
w.distance(zone_a, zone_b) -> int     # walking steps between zones
```

The World never tells the Detector where faults are. `report()` may use ground truth (it's the score).
Scoring rules live in `backend.app.game.rules` (Siddharth); Sohan's RL reward imports them.

## 4. HTTP API (Siddharth → Aditya). Base: `http://<host>:8000`

All JSON. Fixture file for each response in brackets.

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/api/health` | `{"ok": true, "version": "1.0"}` |
| GET | `/api/zones` | Zones with devices and map rectangles [`zones.json`] |
| GET | `/api/levels` | `[{"level_id","n","title","blurb","minutes"}]` [`levels.json`] |
| GET | `/api/readings?zone_id=LAB&metric=energy&start=...&end=...` | `[{"ts","value","expected","occupancy","scheduled","anomaly_id"}]` [`readings_lab_energy.json`] |
| GET | `/api/anomalies?zone_id=&since=` | Incident anomalies (`start`, `end`, `n_intervals`, `actual_total`, `expected_total`, `excess`, `robust_z_max`, `label`), newest first [`anomalies.json`] |
| GET | `/api/recommendations` | Open recommendations with savings [`recommendations.json`] |
| GET | `/api/assumptions` | Assumption table [`assumptions.json`] |
| GET | `/api/summary` | Console KPI strip and floor-plan heat [`summary.json`] |
| GET | `/api/analytics/scorecard` | Detector evaluation per scenario (`iforest_hit_rate`), `confirmed_high`/`confirmed_total`, `genuine_high`/`genuine_total`, `drift_trace`, + 4-variant `ablation` table (all keys passed through) [`scorecard.json`] |
| GET | `/api/analytics/montecarlo` | 1,000-semester results for 3 policies + `top_incidents` with P10/P50/P90 [`montecarlo.json`] |
| GET | `/api/analytics/rl` | Learning curve and held-out baselines (`avg_reward`, `avg_inr_saved`, `avg_points`; all keys passed through) [`rl.json`] |
| GET | `/api/model-card` | Baseline accuracy (CV(RMSE), NMBE per zone) and detector settings [`model_card.json`] |
| GET | `/api/ghost/{night_id}` | AI warden's recorded path for a night [`ghost_level5_seed42.json`] |
| POST | `/api/sessions` body `{"level_id":"level1"}` or `{"seed":42}`, plus `"mode":"rookie"|"assisted"|"ghost"`, `"player":"name"` | `{"session_id","night"}` [`session_created.json`] |
| GET | `/api/join` | `{"url": "http://192.168.x.x:8000/", "qr_svg": "<svg ...>"}` for phones on the hotspot [`join.json`] |
| GET | `/api/leaderboard?night_id=` | `[{"player","points","inr_saved","mode"}]` [`leaderboard.json`] |
| GET | `/api/results/comparison?night_id=level1` | Exact-night headless comparison on real `World` (`nobody`, random `rookie`, `greedy` rule, trained Q-learning `ai_warden` via `rl_qtable.json`, cached per `night_id`) + player's recorded run from `decisions`; every entry has `source`: `"computed"` or `"recorded"` [`results_comparison.json`] |
| GET | `/api/results/detection` | Merged detector scorecard (`scenarios`, `false_alarms_per_week`) + `model_card` `per_zone` accuracy [`results_detection.json`] |
| GET | `/api/forecast?zone_id=&metric=` | Next-24h expected usage + P10–P90 band per zone × metric (96 × 15-min steps, optional filters) [`forecast.json`] |

## 5. WebSocket messages

### `/ws/session/{session_id}` (one game)

Server → client:

| type | When | Fixture |
| --- | --- | --- |
| `tick` | Every game step (default every 6 s real time); `ghost` is `{"zone_id", "x", "y"}` in ghost mode, else null | `ws_tick.json` |
| `alert` | Detector flags a zone (assisted and ghost modes; rookie gets no alerts) | `ws_alert.json` |
| `outcome` | After every player action | `ws_outcome.json` |
| `report` | After the last step | `ws_report.json` |

Client → server:

```json
{"type": "action", "device_id": "LAB-AC-1", "action": "set_timer"}
{"type": "speed", "seconds_per_step": 3}
{"type": "pause"}  {"type": "resume"}
```

### `/ws/console` (facilities console, broadcast)

Server → client: `{"type":"feed", ...}` [`ws_feed.json`] and `{"type":"zone_update", ...}` [`ws_zone_update.json`].

---

## 6. Files Sohan writes for Siddharth to serve (`data_engine/out/`)

| File | Shape |
| --- | --- |
| `greencampus.db` | `contracts/schema.sql` |
| `montecarlo.json` | `fixtures/montecarlo.json` |
| `rl.json` | `fixtures/rl.json` |
| `ghost_<night_id>.json` | `fixtures/ghost_level5_seed42.json` |
| `scorecard.json` | `fixtures/scorecard.json` (`make eval`) |
| `anomalies.json` | `fixtures/anomalies.json` (`make eval`) |
| `assumptions.json` | `fixtures/assumptions.json` (`make mc`) |
| `forecast.json` | `fixtures/forecast.json` (`make forecast`) |
| `models/model_card.json` | `fixtures/model_card.json` (`make train`) |

---

## Change log

- 1.0 — initial contracts (hour 0), including clue objects, savings_range and /api/join.
- 1.1 — train/serve split: Detector moves to data_engine/models (Sohan), World/rules/levels to backend/app/game (Siddharth); physics.zone_reading; /api/model-card; tick.ghost; World tick adds day_type, hour, outdoor_temp_c.
- 1.2 — results dashboard endpoints: `/api/results/comparison?night_id=` and `/api/results/detection`.
- 1.3 — `savings_range(anomaly, n=10000, seed=42)` reads assumptions from `school.yaml`; `data_engine/out/` adds `anomalies.json` and `assumptions.json`.
- 1.4 — `anomalies.json` switches from per-interval rows to incidents (`start`, `end`, `n_intervals`, `actual_total`, `expected_total`, `excess`, `robust_z_max`); `scorecard.json` adds 4-variant `ablation`; `/api/analytics/montecarlo` adds `top_incidents` (P10/P50/P90).
- 1.5 — 24-hour forecast endpoint `GET /api/forecast?zone_id=&metric=` backed by `data_engine/out/forecast.json` (`fixtures/forecast.json`).
- 1.6 — `/api/results/comparison?night_id=` runs real headless `World` policies (trained Q-learning from `rl_qtable.json`, random rookie, greedy rule; cached per `night_id`) + recorded player run with `source` `"computed"`/`"recorded"`; `/api/analytics/scorecard` and `/api/analytics/rl` pass through all keys (`iforest_hit_rate`, `confirmed_high`/`total`, `genuine_high`/`total`, `drift_trace`, `avg_inr_saved`, `avg_points`).
