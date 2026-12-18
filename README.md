<p align="center">
  <img src="docs/images/banner.jpg" alt="GreenCampus Night Warden" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/FastAPI-WebSockets-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/scikit--learn-1.5.2-F7931E?logo=scikitlearn&logoColor=white" alt="scikit-learn">
  <img src="https://img.shields.io/badge/SQLite-local-003B57?logo=sqlite&logoColor=white" alt="SQLite">
  <img src="https://img.shields.io/badge/runs-100%25%20offline-1E2B26" alt="Offline">
  <img src="https://img.shields.io/badge/tests-66%20pytest%20%2B%2021%20smoke-9BE3B5" alt="Tests">
  <img src="https://img.shields.io/badge/brief-EDGE--SW--04-F4D35E" alt="EDGE-SW-04">
</p>

<p align="center"><b>Every room on campus has a normal amount of power and water for each hour.<br>
GreenCampus learns that normal, catches the rooms that drift out of it after classes end,<br>
and tells the night warden <i>exactly</i> what to fix, and what it saves.</b></p>

<p align="center">
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-ml-results">ML results</a> ·
  <a href="#-monte-carlo">Monte Carlo</a> ·
  <a href="#-the-ai-warden-reinforcement-learning">RL warden</a> ·
  <a href="#-the-night-shift-game">The game</a> ·
  <a href="#-api">API</a>
</p>

---

## 🌙 The story

> *2:07 AM. The school is empty. Every light should be off.*
> *But somewhere on campus, a meter is still spinning.*

<p align="center">
  <img src="docs/images/story.gif" alt="Scroll story: the warden wakes, follows the glow to the meter room, and catches the ghost load with his torch" width="80%">
</p>

The website opens with a scroll-driven story: the night warden wakes up, follows the glow down the corridor, finds a **ghost load** draining the meters, and stops it with his torch. Then the real system takes over.

---

## 🧩 The problem

Schools pay for power and water that nobody uses after hours: PCs on standby all weekend, an auditorium AC running after the event, a cistern that leaks till morning, a pump overfilling a full tank.

The bill arrives **a month late, as one number**. It doesn't say which room, which night, or why. Fixed thresholds don't help either: they can't tell a booked rehearsal from an empty hall, and they never catch slow drift.

> India has **14,71,473 schools** (UDISE+ 2024-25). Almost none of them can see their consumption room by room.

---

## ✅ What we built

| The brief asks for | GreenCampus |
|---|---|
| Time-stamped energy/water readings for ≥ 3 zones, with context | **7 zones, 28 devices**, a reading every **15 min** for 8 weeks, with occupancy, timetable, day type and bookings |
| A method beyond manual thresholds | **Expected-use model** (gradient boosting) + **robust z-score** + **Isolation Forest** + **CUSUM** |
| Detect and explain ≥ 2 abnormal scenarios | **5 planted fault types, 5 / 5 detected**, each explained in plain words |
| Interactive dashboard | **Campus dashboard** + a playable **night-shift game** that runs on the same backend |
| Specific recommendations | A fix **per zone and condition**, e.g. *Pump room · overflow → repair the float valve, add a level cut-off* |
| Savings with stated assumptions, estimated ≠ measured | **Measured** (actual − expected) kept apart from **estimated** (Monte Carlo P10–P90, assumptions listed) |
| Local storage and processing | **SQLite + local models**, offline install from pinned wheels, one-click start |
| Optional extras | **24 h forecast**, priority ranking by ₹/day, an **RL AI warden** benchmark |

<table>
  <tr>
    <td width="50%"><img src="docs/images/play.jpg" alt="Play page: the game with the live zone panel"></td>
    <td width="50%"><img src="docs/images/dashboard.jpg" alt="Campus dashboard: 41 problems detected, 5 of 5 scenarios, measured and estimated savings"></td>
  </tr>
  <tr>
    <td align="center"><b>Play</b>: the game runs on the live backend; the panel shows exactly what the AI sees</td>
    <td align="center"><b>Dashboard</b>: readings vs expected, every incident with its fix and savings</td>
  </tr>
</table>

---

## 🏗️ How it works

<p align="center"><img src="docs/images/architecture.jpg" alt="System architecture: campus simulator, ML models, backend, experience" width="100%"></p>

```mermaid
flowchart LR
  A[Meter reading<br/>every 15 min] --> B[Expected use<br/>gradient boosting]
  B --> C[Residual<br/>actual − expected]
  C --> D{Robust z > 3.5<br/>2 readings in a row}
  D -- yes --> E[Isolation Forest<br/>confidence]
  C --> F[CUSUM<br/>slow drift]
  E --> G[Label + specific fix]
  F --> G
  G --> H[WebSocket alert<br/>to the warden]
  H --> I[Warden acts<br/>backend judges]
  I --> J[Dawn report<br/>measured savings]
```

**Train offline, serve live.** The data engine trains everything offline and hands saved models plus a `Detector` class to the backend. The backend streams a live game world over WebSockets and scores every reading as it happens. The website and the game both render from that same session, so the two always show the same numbers.

### The whole ML pipeline on one page

<p align="center"><img src="docs/images/pipeline.jpg" alt="GreenCampus ML pipeline sheet" width="100%"></p>

<details>
<summary><b>1 · Data: a campus simulator with ground truth</b></summary>

The brief asks for simulated campus zones, so we built a proper simulator instead of random numbers.

- `data_engine/config/school.yaml` defines **7 zones** (Classroom 1A, Classroom 1B, Computer lab, Staffroom, Washrooms, Auditorium, Pump room) and **28 devices** with power (kW) or flow (L/min) ratings, a timetable, occupancy, weekends and holidays.
- `physics.zone_reading()` turns the devices that are on into a reading: kW × 0.25 h, or L/min × 15, plus ±8% noise. **The same function drives the live game**, so history and gameplay behave identically.
- **53,760 readings** over 8 weeks at 15-minute steps, stored in SQLite.
- **5 fault types** are planted with exact timestamps (phantom load, empty-but-powered, night leak, overflow, drift), plus **216 genuine high-use events** as traps: the server, the fridge, a booked rehearsal.

Because we know the ground truth, accuracy can be measured honestly. The models never see the labels; they only see readings, like they would with real meters.
</details>

<details>
<summary><b>2 · Expected use: what each room <i>should</i> use</b></summary>

- `HistGradientBoostingRegressor` (absolute-error loss, 300 iterations, learning rate 0.05, 31 leaves).
- Features known at reading time: zone, hour of day, day of week, day type, occupancy, occupied, scheduled, active.
- Refit after dropping each zone's worst 1% residuals, so past faults don't teach the model that waste is normal.
- Checked against **ASHRAE Guideline 14** (CV(RMSE) ≤ 30%, |NMBE| ≤ 10%): **7 of 10** zone-metric pairs pass. The misses come from validation weeks that contain planted faults.
</details>

<details>
<summary><b>3 · Three detectors, each for its own kind of waste</b></summary>

| Detector | Catches | Rule |
|---|---|---|
| **Robust z-score** | Spikes and steady over-use | `0.6745 × (residual − median) / MAD > 3.5`, over-use only, 2 readings in a row (4 for night water), instant above 10.5 |
| **Isolation Forest** | Second opinion on confidence | Novelty detector fitted **only on normal readings** (200 trees, contamination 0.02). Raises an alert to high confidence; never alerts on its own |
| **CUSUM** | Slow drift that never spikes | Daily residual sums, `k = 0.5`, `h = 5`. Pauses on closed days instead of resetting. One alert per room per day |
</details>

---

## 📊 ML results

All numbers come from the evaluation run against the planted ground truth (`data_engine/out/scorecard.json`).

| Scenario | Planted in | Recall | Precision | Caught by |
|---|---|---:|---:|---|
| Phantom load | Computer lab, weekends | 85% | 100% | z-score + Isolation Forest |
| Empty but powered | Auditorium after bookings | 100% | 100% | z-score + Isolation Forest |
| Night leak | Washrooms at night | 100% | n/a | z-score, 4 readings |
| Overflow | Pump room | 100% | n/a | z-score, instant |
| Drift (day level) | Classroom 1A, old AC | 50% | 60% | CUSUM |

<p align="center"><img src="docs/images/results-detection.jpg" alt="Scenario table and ablation chart" width="90%"></p>

**Ablation: every part earns its place.** False alarms over 8 weeks as each component is added:

| Model version | False alarms | Drift caught |
|---|---:|---:|
| Median baseline | 138 | 0% |
| + Gradient boosting | **6** | 0% |
| + Isolation Forest | 6 | 0% |
| + CUSUM (full system) | 10 | **50%** |

### Trust checks

| | |
|---|---|
| **0 / 216** | genuine high-use events wrongly marked high confidence |
| **462 / 543** | real fault alerts confirmed by Isolation Forest |
| **10** | false alarms in 8 weeks (down from 138) |
| **41** | incidents detected across 5 of 7 zones |

> 🟢 **Zero of 216.** Not once did the system tell the warden to switch off something that was supposed to be on.

---

## 💸 Savings: measured vs estimated, never mixed

| | Value | How |
|---|---|---|
| 🟩 **Measured** (8 weeks) | **₹5,384**: 255 kWh + 70,616 L above expected | Actual − expected while flagged (IPMVP avoided-energy approach) |
| 🟨 **Estimated** (per year) | **₹18,960** median for the top 5 fixes (80% range ₹8,245 – ₹34,352) | Monte Carlo, 10,000 draws per incident |

Every estimate lists its assumptions (tariff, water cost, days until fixed, repeats per year, fix success rate) in `school.yaml`, and the dashboard shows them next to every number.

---

## 🎲 Monte Carlo

- **10,000 draws per incident.** Each samples tariff, water cost, days-to-fix, recurrence per year and fix rate from stated ranges, giving **P10 / P50 / P90** savings rather than one guess.
- **1,000 simulated semesters × 3 policies** (no action, threshold-only alerts, AI-assisted warden), all on the **same random draws** (common random numbers) so the comparison is fair.

| Policy | Median ₹ wasted per semester |
|---|---:|
| No action | ₹23,754 |
| Threshold alerts | ₹5,057 |
| **AI warden assisted** | **₹2,634** (−89%) |

The AI-assisted policy beats no action in **every** paired semester.

<p align="center"><img src="docs/images/results-montecarlo.jpg" alt="Monte Carlo semester simulation" width="80%"></p>

---

## 🤖 The AI warden (reinforcement learning)

Can an AI learn to be the warden by itself, with no rules and only rewards?

- **Tabular Q-learning** on the real game world: the same simulator and scoring the player faces.
- **State**: warden's zone, bucketed alert severity per zone, time of night. **Actions**: move, inspect, fix. **Reward**: ₹ of waste avoided minus walking time.
- α = 0.1, γ = 0.97, ε 1.0 → 0.05. Trained until the 500-episode rolling reward changed < 1% over 2,000 episodes: **27,432 episodes**.
- Scored on **200 held-out nights** (seeds 5000–5199) it never trained on.

| Agent | ₹ saved / night | Avg reward | Points |
|---|---:|---:|---:|
| Random rookie | ₹245 | 274 | 0.73 |
| Greedy rule (hand-written) | ₹1,419 | 2,425 | 2.26 |
| **Q-learning AI** | **₹1,409** | **2,441** | 2.24 |

**5.7× a rookie, level with an expert rule, with no rules given.** The dawn report also runs the trained agent on **the exact night the player just played**, so you can see whether you beat it.

<p align="center"><img src="docs/images/results-rl.jpg" alt="RL warden results" width="80%"></p>

> Why tabular? The state space is small and discrete, so a Q-table converges, can be inspected, and runs offline in milliseconds. A saved Q-table ships in `data_engine/artifacts/`, so the demo never retrains.

---

## 🎮 The night-shift game

A top-down pixel-art RPG. You're the night warden, walking a dark campus with a torch. Alerts come live from the backend; you pick the action, and the backend judges it.

| Key | Action |
|---|---|
| `W` `A` `S` `D` / arrows | Walk (`Shift` to run) |
| `E` / `Space` | Open the device menu: **switch off · set a timer · report for repair · leave on** |
| `F` | Torch |
| `L` | Change lighting |
| `M` | Full campus view |
| `Tab` | Audit list |
| `V` | Sound on / off |
| `R` | Jump to the dawn report |

| Night | Title | Fix it (best action) | Trap: leave it on |
|---|---|---|---|
| Level 1 | First shift | Classroom 1B, empty but powered → switch off | Computer lab |
| Level 2 | Phantom loads | Lab PCs + ACs, staffroom → set a timer | Staffroom |
| Level 3 | Water night | Washroom night leak, pump overflow → report for repair | Washrooms |
| Level 4 | Is it really waste? | Auditorium after the booking → switch off · Classroom 1A drift → report | Auditorium rehearsal, lab |
| Level 5 | Night shift challenge | Lab phantom load, washroom leak, empty auditorium | Computer lab |
| Random | Surprise | Seeded mix (`?seed=N`) | Random |

Every night comes from `backend/app/game/levels/levelN.json`. Each event lists its best action and the other acceptable ones, so the backend's judgement is fully transparent.

At 06:00 the **dawn report** adds up points, ₹ saved, faults fixed and traps respected, and compares you with a rookie and the AI warden on the same night.

---

## 🚀 Quick start

### Windows (one click, offline)

```powershell
git clone https://github.com/SohanVarkhedi/ECOHAUNT.git
cd ECOHAUNT
.\run_demo.bat
```

If a `wheels\` folder is present, it installs fully offline. Then open **http://localhost:8000**. The first run builds the data and trains the models (about 30 s); after that it starts in about 3 s.

### macOS / Linux

Using the Makefile: `make setup && make data && make train && make run`. Or step by step:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m data_engine.build                # simulate 8 weeks of campus readings → SQLite
python -m data_engine.models.train         # expected-use model, Isolation Forest, CUSUM
python -m data_engine.analytics.evaluate   # scorecard, incidents, ablation
python -m data_engine.analytics.montecarlo # savings ranges + semester simulation
python -m data_engine.analytics.forecast   # next-24 h forecast
python -m data_engine.analytics.rl_agent --from-artifacts   # load the trained Q-table (no retraining)

uvicorn backend.app.main:app --port 8000
```

| Page | What's there |
|---|---|
| `/` | The story, then the campus plan with this week's biggest leaks |
| `/solution.html` | A chalk lesson that draws itself step by step as you scroll |
| `/play.html` | The game + live panel + dawn report (pick a level above the game) |
| `/results.html` | The campus dashboard |

**Reset before a demo:** `python backend/scripts/reset_demo.py` clears sessions and the leaderboard.

---

## 🔌 API

| Endpoint | Returns |
|---|---|
| `GET /api/health` | Status + model version |
| `GET /api/zones` · `GET /api/levels` | Zones and devices · game nights |
| `GET /api/readings?zone_id=&metric=` | Readings with expected use and flags |
| `GET /api/anomalies` | Detected incidents (start, end, label, excess, confidence) |
| `GET /api/recommendations` | Fix per zone and condition, measured + estimated savings |
| `GET /api/assumptions` | Every assumption behind the estimates |
| `GET /api/summary` | Latest-night KPIs and zone status |
| `GET /api/analytics/scorecard` | Recall, precision, ablation, trust checks, drift trace |
| `GET /api/analytics/montecarlo` | Policy distributions + top incidents P10/P50/P90 |
| `GET /api/analytics/rl` | Learning curve + held-out evaluation |
| `GET /api/forecast?zone_id=&metric=` | Next 24 h with a P10–P90 band |
| `GET /api/model-card` | Baseline details + Guideline 14 per zone |
| `GET /api/results/comparison?night_id=` | You vs rookie vs greedy vs AI on that exact night |
| `POST /api/sessions` → `WS /ws/session/{id}` | A live night: `tick`, `alert`, `outcome`, `report` |

Full shapes live in [`contracts/CONTRACTS.md`](contracts/CONTRACTS.md) (v1.6), with fixtures in `contracts/fixtures/`.

---

## 🗂️ Repository layout

```
ECOHAUNT/
├── data_engine/            # simulator, models, analytics (trained offline)
│   ├── config/school.yaml  # zones, devices, timetable, assumptions
│   ├── simulate.py  physics.py  features.py  build.py
│   ├── models/             # baseline, robust z, iforest, cusum, detector, train
│   ├── analytics/          # evaluate, montecarlo, rl_agent, forecast
│   ├── artifacts/          # trained Q-table + rl.json (shipped)
│   └── out/                # generated: DB, models, scorecard… (gitignored)
├── backend/                # FastAPI + WebSockets + SQLite
│   ├── app/                # main, session, recommend, savings, results, db
│   │   └── game/           # World, rules, levels/*.json
│   ├── scripts/            # smoke.py, reset_demo.py
│   └── tests/
├── frontend/               # website (story, lesson, play, dashboard)
│   ├── js/  css/  vendor/  fonts/  assets/
│   └── game/               # pixel-art game: index.html, js/hooks.js, js/link.js
├── contracts/              # CONTRACTS.md, schema.sql, fixtures/
├── docs/                   # METHODS.md, images
├── scripts/check_contracts.py
├── requirements.txt
└── run_demo.bat
```

---

## 🧪 Testing

```bash
pytest                              # 66 tests: data engine, backend, golden contract tests
python scripts/check_contracts.py   # every fixture matches the contract
python backend/scripts/smoke.py     # 21 checks: every endpoint + a full headless Level 1 night
```

The **golden test** makes sure every live response has every key and type the frontend expects, so the game, the website and the backend can't drift apart.

---

## 🌍 Impact (SDGs)

| SDG | How |
|---|---|
| **6** Clean water (6.4) | Night leaks and tank overflows caught the same night |
| **7** Clean energy (7.3) | Standby loads and empty-but-powered rooms switched off |
| **12** Responsible consumption (12.2) | Resource use measured room by room |
| **13** Climate action (13.3) | Every kWh saved shown with its CO₂ |
| **4** Quality education (4.7) | The game teaches sustainability on the school's own data |

---

## 🛣️ Roadmap

- [x] Simulator, models, backend, game, website, all offline
- [x] Same-night AI comparison, measured vs estimated savings
- [ ] Real meters: clamp-on energy and pulse water sensors streaming into the same backend
- [ ] Retrain per school on its own history; multi-campus view
- [ ] Alerts on the warden's phone with the fix attached
- [ ] What-if planner: try a timer or a repair before buying it

---

## 📝 A note on the data

All readings are **simulated**, as EDGE-SW-04 asks for simulated zones. That's deliberate: with planted ground truth, every accuracy figure above can be measured, not guessed. The pipeline only needs time-stamped readings per zone plus a timetable, so a real school's meter feed drops into the same schema.

---

## 👥 Team

| | Built |
|---|---|
| **Sohan Varkhedi** | Data engine: simulator, expected-use model, detectors, Monte Carlo, RL warden, forecast · website |
| **Siddharth** | Backend: FastAPI, WebSocket game world, contracts, recommendations, savings, same-night comparison, game ↔ backend wiring |
| **Aditya** | The night-shift game: pixel-art campus, warden, torch, rooms, devices, GameAPI |

<p align="center">
  <img src="docs/images/results-trust.jpg" alt="Alerts the warden can trust" width="70%">
</p>

<p align="center"><b><i>Know what every room should use. Notice when it doesn't. Act fast.</i></b><br>
<b>Caught before sunrise. 🌅</b></p>
