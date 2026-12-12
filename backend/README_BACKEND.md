# ECOHAUNT Backend Guide (for Frontend / Dashboard)

Owner: **Siddharth** (`backend/`).  
Contract reference: `contracts/CONTRACTS.md` (v1.6). Fixtures: `contracts/fixtures/`.

Everything runs locally on one machine at `http://localhost:8000` (single unified dashboard: Night Warden game built in + Facilities Console + Results & Analysis section; no internet needed at runtime).

---

## 1. Running the Backend Locally (Windows PowerShell)

### First-time setup (with internet, or offline using `wheels/`)
```powershell
# Create virtual environment
python -m venv .venv

# Install online:
.\.venv\Scripts\python -m pip install -r requirements.txt

# OR install 100% offline from local wheels/ cache:
.\.venv\Scripts\python -m pip install --no-index --find-links wheels -r requirements.txt
```

### Build data, train models, and start the server
```powershell
# 1. Build 8 weeks of simulated readings + ground truth -> data_engine/out/greencampus.db
.\.venv\Scripts\python -m data_engine.build

# 2. Train anomaly detector -> data_engine/out/models/
.\.venv\Scripts\python -m data_engine.models.train

# 3. Run evaluation, Monte Carlo, 24h forecast, and copy pre-trained RL artifacts (never train RL at demo time):
.\.venv\Scripts\python -m data_engine.analytics.evaluate
.\.venv\Scripts\python -m data_engine.analytics.montecarlo
.\.venv\Scripts\python -m data_engine.analytics.forecast
.\.venv\Scripts\python -m data_engine.analytics.rl_agent --from-artifacts

# 4. Start FastAPI + WebSockets + static frontend/
.\.venv\Scripts\python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

- **App / Game:** `http://localhost:8000/`
- **Facilities Console:** `http://localhost:8000/console.html`
- **Mock mode (reads `contracts/fixtures/`, no DB needed):** append `?mock=1` to either URL
- **Quick smoke check (no server needed):** `.\.venv\Scripts\python backend/scripts/smoke.py`

> **Empty vs. Missing DB behavior:** If `data_engine/out/greencampus.db` or a model/analytics JSON file does not exist yet, the backend falls back to `contracts/fixtures/`. Once the DB exists, queries with 0 matching rows return `[]` (or an empty summary object), never fake fixture rows.

---

## 2. HTTP Endpoints

Base URL: `http://localhost:8000` (same-origin via `frontend/js/net.js`).

### `GET /api/health`
- **Feeds:** App boot / connection health badge
- **Example response:**
```json
{"ok": true, "version": "1.0"}
```

### `GET /api/zones`
- **Feeds:** Game tilemap zone rectangles + device list; Console zone filter & floor-plan layout
- **Example response:**
```json
[
  {
    "zone_id": "LAB",
    "name": "Computer lab",
    "metrics": ["energy"],
    "map": {"x": 1, "y": 3, "w": 14, "h": 10},
    "devices": [
      {
        "device_id": "LAB-PC_BANK-1",
        "kind": "pc_bank",
        "label": "PC bank (30 PCs)",
        "rated_kw": 3.0,
        "rated_lpm": 0.0,
        "always_on": false
      }
    ]
  }
]
```

### `GET /api/levels`
- **Feeds:** Game level selector cards (Levels 1–5) + Results comparison night picker
- **Example response:**
```json
[
  {
    "level_id": "level1",
    "n": 1,
    "title": "First shift",
    "blurb": "Learn the radio and switch off a classroom left on.",
    "minutes": 4
  }
]
```

### `POST /api/sessions`
- **Feeds:** Starting a game shift (pass `{"level_id": "level1"}` or `{"seed": 42}`, plus `"mode": "rookie"|"assisted"|"ghost"`, `"player": "Name"`)
- **Example response:**
```json
{
  "session_id": "S-7f3a",
  "night": {
    "night_id": "level1",
    "level_id": "level1",
    "title": "First shift",
    "day_type": "weekday",
    "start": "18:00",
    "end": "06:00",
    "step_min": 15,
    "seed": 101,
    "briefing": [{"speaker": "Facilities head", "text": "Evening, warden. The school is empty after 17:30."}],
    "events": []
  }
}
```

### `GET /api/summary`
- **Feeds:** Console KPI strip (`inr_wasted_today`, `kwh_today`, `l_today`, `open_alerts`, `inr_saved_by_wardens`), floor-plan heatmap (`zones[].ratio` = highest actual/expected metric ratio), and 24-hour priority ranking (`priority`)
- **Example response:**
```json
{
  "as_of": "2026-11-03T02:15",
  "kpis": {
    "inr_wasted_today": 2140.0,
    "kwh_today": 412.0,
    "l_today": 9800.0,
    "open_alerts": 2,
    "inr_saved_by_wardens": 118.0
  },
  "zones": [{"zone_id": "LAB", "status": "alert", "ratio": 17.5}],
  "priority": [{"zone_id": "LAB", "inr_per_day": 180.0, "confidence": "high"}]
}
```

### `GET /api/readings?zone_id=LAB&metric=energy&start=&end=`
- **Feeds:** Console zone trend chart (actual vs. expected curve + anomaly markers)
- **Example response:**
```json
[
  {
    "ts": "2026-11-02T02:00",
    "value": 1.05,
    "expected": 0.06,
    "occupancy": 0,
    "scheduled": false,
    "anomaly_id": "A0001"
  }
]
```

### `GET /api/anomalies?zone_id=&since=` *(Contract v1.4 — Incidents)*
- **Feeds:** Console incident table (newest first) and `/api/readings` incident highlighting (`start <= ts <= end`). Consecutive flagged intervals are grouped into incidents (`start`, `end`, `n_intervals`, `actual_total`, `expected_total`, `excess`, `robust_z_max`). Drift (`CUSUM`) arrives as one alert per zone per day.
- **Example response:**
```json
[
  {
    "anomaly_id": "A0003",
    "zone_id": "LAB",
    "metric": "energy",
    "label": "phantom_load",
    "start": "2026-11-03T02:00",
    "end": "2026-11-03T05:45",
    "n_intervals": 16,
    "actual_total": 16.8,
    "expected_total": 0.96,
    "excess": 15.84,
    "robust_z_max": 11.2,
    "iforest": true,
    "confidence": "high",
    "explanation": "LAB drew 16.8 kWh from 02:00 to 05:45 with nobody inside; expected 0.96.",
    "acknowledged": false
  }
]
```

### `GET /api/recommendations`
- **Feeds:** Console recommendation cards — cleanly separates `observed_excess` (`kind: "measured"`) from `estimated_annual` (`kind: "estimated"` P10/P50/P90; includes `l` for water labels)
- **Example response:**
```json
[
  {
    "rec_id": "R1",
    "anomaly_id": "A0003",
    "zone_id": "LAB",
    "label": "phantom_load",
    "title": "Auto-shutdown PCs at 18:30 and put the 4 ACs on a timer",
    "detail": "Set the OS power policy to shut down lab PCs at 18:30...",
    "observed_excess": {"kwh": 236.0, "l": 0.0, "inr": 1723.0, "window": "Fri 18:00 to Mon 08:00", "kind": "measured"},
    "estimated_annual": {
      "kwh": {"p10": 1850.0, "p50": 2760.0, "p90": 3400.0},
      "inr": {"p10": 14000.0, "p50": 20100.0, "p90": 26000.0},
      "co2_kg": {"p50": 2007.0},
      "kind": "estimated"
    },
    "assumptions": ["tariff", "recurrence_phantom", "fix_effectiveness_schedule", "emission_factor"]
  }
]
```

### `GET /api/assumptions`
- **Feeds:** Console / Results transparent assumptions table (tariff, water cost, CO₂ factor, recurrences, fix effectiveness)
- **Example response:**
```json
[
  {
    "key": "tariff",
    "label": "Electricity tariff",
    "value": 7.3,
    "unit": "INR/kWh",
    "basis": "KERC LT-2 educational energy charge 6.75 + 0.56 true-up from May 2026; check against the school's bill"
  }
]
```

### `GET /api/leaderboard?night_id=`
- **Feeds:** Game / Results top scores table (only scored actions count; repeat actions do not inflate totals)
- **Example response:**
```json
[
  {"player": "Siddharth", "points": 2.0, "inr_saved": 48.18, "mode": "assisted"}
]
```

### `GET /api/results/comparison?night_id=level1` *(Contract v1.6)*
- **Feeds:** Dawn report & Results comparison chart (`Nobody on duty`, `Rookie (random)`, `Greedy rule`, `You` when recorded, `AI warden (Q-learning)`). Runs real headless `World` plays on that exact night (using Sohan's trained `data_engine/artifacts/rl_qtable.json` via `rl_agent.load_qtable`, cached per `night_id`) plus the player's recorded run from `decisions`. Every entry has `source: "computed"` or `"recorded"` (no simulated stand-ins).
- **Example response:**
```json
{
  "night_id": "level1",
  "title": "First shift",
  "entries": [
    {"key": "nobody", "label": "Nobody on duty", "source": "computed", "inr_wasted": 50.59, "kwh_wasted": 6.93, "l_wasted": 0.0, "inr_saved": 0.0, "points": 0.0},
    {"key": "rookie", "label": "Rookie (random)", "source": "computed", "inr_wasted": 50.59, "kwh_wasted": 6.93, "l_wasted": 0.0, "inr_saved": 0.0, "points": 1.0},
    {"key": "greedy", "label": "Greedy rule", "source": "computed", "inr_wasted": 8.43, "kwh_wasted": 1.15, "l_wasted": 0.0, "inr_saved": 42.16, "points": 2.0},
    {"key": "assisted", "label": "You", "source": "recorded", "inr_wasted": 1.21, "kwh_wasted": 0.17, "l_wasted": 0.0, "inr_saved": 49.38, "points": 2.0},
    {"key": "ai_warden", "label": "AI warden (Q-learning)", "source": "computed", "inr_wasted": 8.43, "kwh_wasted": 1.15, "l_wasted": 0.0, "inr_saved": 42.16, "points": 2.0}
  ]
}
```

### `GET /api/results/detection` *(Contract v1.2)*
- **Feeds:** Results dashboard Detection & Model Accuracy charts (merges Sohan's `scorecard.json` + `model_card.json` `per_zone` metrics)
- **Example response:**
```json
{
  "model_version": "gbr-2026-12-12T03:10",
  "baseline_model": "HistGradientBoostingRegressor",
  "false_alarms_per_week": 1.4,
  "scenarios": [
    {"scenario": "phantom_load", "precision": 0.94, "recall": 1.0, "median_delay_steps": 2}
  ],
  "per_zone": [
    {"zone_id": "LAB", "metric": "energy", "cv_rmse": 0.18, "nmbe": -0.02, "r2": 0.91, "passes_g14": true}
  ]
}
```

### `GET /api/forecast?zone_id=&metric=` *(Contract v1.5)*
- **Feeds:** Forecast chart: expected line + P10-P90 shaded band per zone (next 24 hours, 96 × 15-min steps per metered zone × metric; both `zone_id` and `metric` filters are optional)
- **Example response:**
```json
{
  "as_of": "2026-11-29T23:45",
  "horizon_hours": 24,
  "basis": "GBR baseline (models.baseline); schedule/occupancy/outdoor_temp_c = each zone's historical average at the forecasted day_type/hour/minute; P10-P90 band = validation-week (weeks 7-8) residual quantiles per zone x metric x active, added to the point forecast.",
  "zones": [
    {
      "zone_id": "LAB",
      "metric": "energy",
      "unit": "kWh",
      "points": [
        {"ts": "2026-11-30T09:00", "expected": 2.493, "p10": 2.228, "p90": 2.788}
      ],
      "total": {"expected": 94.96, "p10": 82.69, "p90": 105.62}
    }
  ]
}
```

### `GET /api/analytics/scorecard` *(Contract v1.4)*
- **Feeds:**
  - **Scenario Detection Scorecard Table/Bars** (`scenarios[]`: per-scenario `precision`, `recall`, `median_delay_steps` + `false_alarms_per_week` + `false_alarms_per_zone`)
  - **Model Ablation Comparison Chart** (`ablation[]`: all 4 variants — `median_baseline`, `gbr_baseline`, `gbr_plus_iforest`, `gbr_plus_iforest_plus_cusum` — showing recall per scenario and total `false_alarms`)
- **Example response:**
```json
{
  "scenarios": [
    {"scenario": "phantom_load", "precision": 0.94, "recall": 0.95, "median_delay_steps": 0}
  ],
  "false_alarms_per_week": 1.375,
  "ablation": [
    {"variant": "median_baseline", "scenarios": [{"scenario": "phantom_load", "recall": 0.94}, {"scenario": "drift", "recall": 0.0}], "false_alarms": 138},
    {"variant": "gbr_baseline", "scenarios": [{"scenario": "phantom_load", "recall": 0.95}, {"scenario": "drift", "recall": 0.0}], "false_alarms": 6},
    {"variant": "gbr_plus_iforest", "scenarios": [{"scenario": "phantom_load", "recall": 0.95}, {"scenario": "drift", "recall": 0.0}], "false_alarms": 6},
    {"variant": "gbr_plus_iforest_plus_cusum", "scenarios": [{"scenario": "phantom_load", "recall": 0.95}, {"scenario": "drift", "recall": 0.5}], "false_alarms": 11}
  ]
}
```

### `GET /api/analytics/montecarlo` *(Contract v1.4)*
- **Feeds:**
  - **Semester Policy Cost Distribution Histogram & Box/Error Bars** (`policies[]`: all 3 policies — `no_action`, `threshold_only`, `ai_warden_assisted` — with `inr` `{p10, p50, p90}` and `hist` `[[bin_edge, count], ...]`, plus headline `p_ai_beats_status_quo`)
  - **Cumulative Semester Waste Curves** (`curves_sample`: `status_quo` vs. `ai_alerts` over semester days)
  - **Top Incidents Annual Savings Range Chart** (`top_incidents[]`: top 5 open incidents ranked by `estimated_annual_inr.p50`, each with `measured_inr`, `estimated_annual_inr`, `estimated_annual_kwh`, and `estimated_annual_l` `{p10, p50, p90}`)
- **Example response:**
```json
{
  "runs": 1000,
  "policies": [
    {"policy": "no_action", "inr": {"p10": 19426.63, "p50": 23754.32, "p90": 29261.7}, "hist": [[15049.43, 38]]},
    {"policy": "threshold_only", "inr": {"p10": 4135.93, "p50": 5057.29, "p90": 6229.82}, "hist": [[3204.02, 38]]},
    {"policy": "ai_warden_assisted", "inr": {"p10": 2154.03, "p50": 2633.88, "p90": 3244.54}, "hist": [[1668.68, 38]]}
  ],
  "p_ai_beats_status_quo": 1.0,
  "curves_sample": {"status_quo": [[0, 0.0], [112, 23754.32]], "ai_alerts": [[0, 0.0], [112, 2633.88]]},
  "top_incidents": [
    {
      "anomaly_id": "A0004",
      "zone_id": "LAB",
      "metric": "energy",
      "label": "empty_but_powered",
      "start": "2026-10-16T18:00",
      "end": "2026-10-17T08:45",
      "excess": 134.64,
      "measured_inr": 982.87,
      "estimated_annual_inr": {"p10": 19500.0, "p50": 32400.0, "p90": 48900.0},
      "estimated_annual_kwh": {"p10": 2680.0, "p50": 4450.0, "p90": 6720.0},
      "estimated_annual_l": {"p10": 0.0, "p50": 0.0, "p90": 0.0}
    }
  ]
}
```

### `GET /api/analytics/rl` (`404` for unknown `/api/analytics/{name}`)
- **Feeds:** Results / Method RL learning curve (`learning_curve`) and held-out policy `baselines`

### `GET /api/model-card`
- **Feeds:** Method / Model Card panel (training split, baseline model, per-zone CV(RMSE)/NMBE/R²/G14 pass, robust z, Isolation Forest, CUSUM settings)
- **Example response:**
```json
{
  "version": "gbr-2026-12-12T03:10",
  "trained_at": "2026-12-12T03:10",
  "train_weeks": [1, 6],
  "valid_weeks": [7, 8],
  "seed": 42,
  "baseline": {"model": "HistGradientBoostingRegressor", "per_zone": []},
  "robust_z": {"threshold": 3.5, "persist": {"energy": 2, "water_night": 4}},
  "iforest": {"n_estimators": 200, "contamination": 0.02},
  "cusum": {"k": 0.5, "h": 5.0}
}
```

### `GET /api/ghost/{night_id}`
- **Feeds:** Ghost replay preview / Results ghost warden summary
- **Example response:**
```json
{
  "night_id": "seed42",
  "policy": "q_learning",
  "path": [{"step": 0, "zone_id": "CABIN"}, {"step": 6, "zone_id": "LAB"}],
  "actions": [{"step": 6, "device_id": "LAB-AC-1", "action": "set_timer"}],
  "score": {"points": 3.2, "inr_saved": 2380}
}
```

---

## 3. WebSockets

### `/ws/session/{session_id}` — Live Game Shift

**Client → Server messages** (malformed JSON or invalid actions are safely ignored):
```json
{"type": "action", "device_id": "C1B-LIGHT-1", "action": "switch_off"}
{"type": "speed", "seconds_per_step": 3}
{"type": "pause"}
{"type": "resume"}
```
Valid `action` values: `switch_off`, `set_timer`, `report_maintenance`, `leave_on`.

**Server → Client messages:**

1. **`tick`** — Feeds Game HUD (clock, score, ₹ meter), glowing/dripping devices, inspect mini-chart, ghost warden sprite (`ghost` is `{"zone_id","x","y"}` in `ghost` mode, else `null`). Normal zones have `"alert_id": null` (never `""`); `rookie` mode always sends `"alert_id": null`.
```json
{
  "type": "tick",
  "session_id": "S-7f3a",
  "clock": "20:15",
  "step": 9,
  "zones": [
    {"zone_id": "C1B", "energy_kwh": 0.17, "expected_kwh": 0.02, "water_l": null, "expected_l": null, "occupancy": 0, "scheduled": false, "alert_id": "A0001"}
  ],
  "devices": [{"device_id": "C1B-LIGHT-1", "on": true, "kw": 0.36, "flow_lpm": 0.0}],
  "score": {"points": 0.0, "inr_saved": 0.0, "inr_wasted": 4.82, "kwh_saved": 0.0, "l_saved": 0.0, "co2_kg_saved": 0.0},
  "ghost": null
}
```

2. **`alert`** — Feeds GreenPad radio banner & map pulse (`assisted` and `ghost` modes only; never sent in `rookie` mode).
```json
{
  "type": "alert",
  "alert_id": "A0001",
  "clock": "20:00",
  "zone_id": "C1B",
  "metric": "energy",
  "actual": 0.17,
  "expected": 0.02,
  "robust_z": 9.4,
  "iforest": true,
  "confidence": "high",
  "label": "phantom_load",
  "message": "Classroom 1B: 0.17 kWh in 15 min, expected 0.02. Nobody inside, no class scheduled."
}
```

3. **`outcome`** — Feeds action result toast + estimated annual savings range (`{"p10":0,"p50":0,"p90":0}` on false alarms; water fixes report litres saved).
```json
{
  "type": "outcome",
  "event_id": "E1",
  "clock": "20:30",
  "zone_id": "C1B",
  "device_id": "C1B-LIGHT-1",
  "action": "switch_off",
  "result": "fixed_right",
  "points": 1.0,
  "inr_effect": 45.77,
  "kwh_saved": 6.27,
  "l_saved": 0.0,
  "message": "Switch off applied on C1B-LIGHT-1 in Classroom 1B. Saves about 6.3 kWh before morning.",
  "recommendation": {
    "text": "Add a 'last out switches off' checklist for Classroom 1B...",
    "estimated_annual_inr": {"p10": 980, "p50": 1240, "p90": 1520}
  }
}
```

4. **`report`** — Feeds Dawn Report modal (sent after step 48 / `06:00`; session is cleaned up automatically afterwards).
```json
{
  "type": "report",
  "session_id": "S-7f3a",
  "night_id": "level1",
  "player": "Warden",
  "mode": "assisted",
  "totals": {"points": 2.0, "max_points": 2.0, "inr_saved": 48.18, "inr_wasted": 2.41, "kwh_saved": 6.6, "l_saved": 0.0, "co2_kg_saved": 4.8},
  "baseline_if_nobody": {"inr_wasted": 50.59, "kwh": 6.93, "l": 0.0},
  "by_skill": {"phantom": 1.0, "water": null, "judgement": 1.0},
  "items": [{"event_id": "E1", "zone_id": "C1B", "result": "fixed_right", "points": 1.0}],
  "ghost": null
}
```

### `/ws/console` — Live Console Broadcast

1. **`feed`** — Feeds live warden activity ticker (`delta_kw` = actual kW switched off).
```json
{"type": "feed", "clock": "20:00", "zone_id": "C1B", "text": "Warden: switch off on C1B-LIGHT-1", "delta_kw": -0.66, "session_id": "S-7f3a"}
```

2. **`zone_update`** — Feeds live floor-plan heatmap update with post-action meter values.
```json
{"type": "zone_update", "zone_id": "C1B", "status": "normal", "ratio": 0.0, "energy_kwh": 0.0, "expected_kwh": 0.02}
```
