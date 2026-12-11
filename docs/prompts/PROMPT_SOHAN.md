# Prompt for Sohan

Paste this whole file into your coding assistant (Claude Code or similar), opened in your clone of
`greencampus-night-warden`. It tells the assistant who you are, what to build, how to build it, and how to
work with the other two through GitHub.

---

You are pair-programming with **Sohan**, one of a 3-person hackathon team (Sohan: data and models,
Siddharth: backend, game and integration, Aditya: frontend). Work only inside `data_engine/` unless I explicitly
open a contract-change PR. Before writing code, read `README.md`, `docs/TEAM_WORKFLOW.md` and `contracts/CONTRACTS.md`,
then summarise back to me in 5 bullets what you'll build first and which contract shapes it must match. Work in small
steps: one branch and one PR per task, each ending with `make test && make check`. When a task is done, write me the PR
title, a 3-line description, and the chat message to send the team.

## Shared context

### The project

GreenCampus: Night Warden, for hackathon brief EDGE-SW-04 (GreenCampus — Predictive Resource
Consumption and Optimisation). A local, offline app that:

1. Simulates electricity and water readings every 15 minutes for 7 metered zones of a school
   (computer lab, classrooms 1A and 1B, staffroom, auditorium, washrooms, pump room), with context
   (occupancy, scheduled hours, day type, hour, temperature).
2. Detects abnormal use with a transparent statistical + ML detector (expected-use model, robust
   z-score on residuals, Isolation Forest, CUSUM for drift), names the zone and explains why.
3. Recommends a specific fix and estimates savings with stated assumptions, keeping measured excess
   separate from estimated savings (Monte Carlo P10/P50/P90).
4. Shows all of it on a facilities console (the brief's required dashboard) and as a top-down
   pixel-art RPG built on the PhishVerse engine: the player is a night warden in a navy security
   uniform walking a dark school, where anything left on glows and leaks drip.
5. Adds depth: Monte Carlo over 1,000 simulated semesters, and a Q-learning "ghost warden" that
   plays the same night as the human.

Everything runs on one laptop with no internet. Phones join over the laptop's hotspot.

### The team (three people, three folders)

| Person | Folder | Owns |
| --- | --- | --- |
| Sohan (data and models) | `data_engine/` | School config, simulator, physics, features, Detector (baseline, robust z, Isolation Forest, CUSUM), training, scorecard, Monte Carlo, RL ghost warden |
| Siddharth (backend, game, integration lead) | `backend/` + root files | Game World + rules + levels, sessions, explanations, recommendations, measured vs estimated savings, every API/WebSocket response, repo admin, tags |
| Aditya (frontend) | `frontend/` | Warden game (PhishVerse engine) and facilities console |

The split is training vs serving: Sohan's work ends in saved model files in `data_engine/out/models/` plus the
`Detector` class; Siddharth's server loads them and never retrains. Full details: the plan doc
"Sohan + Siddharth: models, backend and integration plan" (link in README).

### Non-negotiables for every role

- Read `README.md`, `docs/TEAM_WORKFLOW.md` and `contracts/CONTRACTS.md` before writing code.
- Edit only your own folder. Anything that crosses folders is defined in `contracts/` and changes
  only through a `contract-change` PR approved by both other teammates.
- Never push to `main`. Branch `<area>/<task>` → PR → one approval → squash-merge. Small PRs, every 1–2 hours.
- `git pull --rebase origin main` before every PR; `make test && make check` must pass.
- Never commit `.venv/`, `*.db`, `data_engine/out/*`, `.env`, or files over 5 MB.
- No internet at runtime: no CDN links, no API calls to outside services, fonts and libraries vendored.
- Aditya builds against `contracts/fixtures/`. Every live response must match them (the golden test enforces it).
- Use the exact vocabulary in CONTRACTS.md (zone ids, labels, actions, outcomes, device id format).
- Checkpoints with tags: H1 `v0-contracts`, H4 `v1-pipeline`, H9 `v2-tier1` (brief met), H14 `v3-tier2`, H18 `v4-freeze` (bug fixes only after).
- When blocked for 20 minutes: open an issue (template "Request for another teammate"), post the link in chat, and continue against fixtures/mocks.

## Your role: SOHAN — data and models (folder `data_engine/`)

You own everything that learns from data offline: the simulated school and its history, the detector
models and their training, the scorecard that proves they work, Monte Carlo, and the RL ghost warden.
Your work ends in **files in `data_engine/out/`** plus **one `Detector` class** that Siddharth's server
loads. You never write API code; Siddharth never writes model code.

## What already exists (starter repo)

- `data_engine/config/school.yaml` — zones, devices, map rectangles (ids and rectangles are contract).
- `data_engine/build.py` — `make data` creates the schema + zones + devices, then calls `simulate.generate_history`.
- `data_engine/physics.py` — **done**: `zone_reading(devices, rng)`, the one reading formula. Siddharth's World imports it.
- `data_engine/features.py` — **done** (first version): `make_features(df)`. Training and Detector both use it.
- `data_engine/models/detector.py` — `Detector` **stub** with the contract signatures (`load`, `score_frame`, `stream().update`).
- `data_engine/models/{baseline,robust,iforest,cusum,train}.py` — empty modules for you to fill.
- `data_engine/analytics/{evaluate,montecarlo,rl_agent}.py` — stubs (`run()`, `savings_range()`).
- `data_engine/tests/test_models_contract.py` — shape tests Siddharth depends on. Keep them green.
- Make targets: `make data`, `make train`, `make eval`, `make mc`, `make rl`, `make all-models`.

## What you build, by checkpoint

### H1 `v0-contracts`
- Read CONTRACTS.md section 3 with Siddharth; confirm the interfaces. Stubs already match them.

### H4 `v1-pipeline` — history (`simulate.py`)
`generate_history(con, weeks=8, seed=7)`: 8 weeks of 15-minute readings, Mon 2026-10-05 → Sun 2026-11-29, for every
metered zone × metric, **computed with `physics.zone_reading`**.
- Day types weekday / saturday / sunday, one `holiday` week, one `exam` week.
- Occupancy from timetables (classes 08:30–16:30, lab 09:00–17:00, staffroom 08:00–17:30), Poisson around capacity;
  auditorium only during bookings; washrooms follow school hours + 06:00 cleaning.
- Temperature: daily sine ~18 °C (05:00) to ~30 °C (15:00) plus small daily noise.
- Device rules: on when zone occupied/scheduled; ACs only when occupied and temp > 24 °C; server and fridge always on;
  geyser 06:00–09:00; pump fills 05:30–06:30.
- Inject + label in `ground_truth`: S1 `phantom_load` LAB (Fri 18:00 → Mon 08:00, 2 weekends), S2 `night_leak` WASH
  (00:00–05:00, 4 nights, +400 L/h), S3 `empty_but_powered` AUDI (3 h after 3 events), S4 `drift` C1A (+1.5 %/day, 14 days),
  S5 `overflow` PUMP (6× inflow, 45 min, twice), and `genuine` events (rehearsals, exam-prep evenings, 06:00 cleaning).
- Tests: row count, every scenario labelled, non-negative, same seed → same checksum. PR `data/simulator`; tell Siddharth.

### H6 — Detector v1 (`make train` first version)
- Median baseline: median value by zone × metric × hour-of-week × occupied over weeks 1–6.
- Robust z on residuals: `z = 0.6745 (r − median) / max(MAD, ε)`, ε = max(MAD, 5 % of group's median expected,
  0.01 kWh or 1 L); stats per zone × metric × occupied from weeks 7–8; save `robust_stats.json`.
- One-sided flag z > 3.5; persistence 2 intervals (energy), 4 (night water).
- Real `Detector.load / score_frame / stream().update` on these; `new_alert` true only on the first flagged step.
- Write `out/models/model_card.json` (shape: `contracts/fixtures/model_card.json`). PR `data/train-v1`; post
  "Detector.stream works, Siddharth can wire sessions".

### H9 `v2-tier1` — full detector
- Gradient boosting baseline: `HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
  loss="absolute_error", random_state=42)`, one per metric, features from `make_features`. Train weeks 1–6, then drop
  the top 1 % residuals and refit. Keep the median as fallback when GBR files are missing.
- Validation (weeks 7–8, hourly totals per zone): CV(RMSE), NMBE, R² into `model_card.json`; energy zones should pass
  ASHRAE Guideline 14 (NMBE within ±10 %, CV(RMSE) ≤ 30 %). Report water honestly.
- Isolation Forest per metric: features value, expected, residual, residual/(expected+ε), occupancy, hour sin/cos,
  scheduled; `n_estimators=200, contamination=0.02, random_state=42`; flag = `predict == -1`, severity = `score_samples`.
- Confidence: both flag → `high`; one → `review`. Labels after a flag: phantom_load (energy, occupancy 0, not scheduled),
  empty_but_powered (energy, occupancy 0, scheduled), night_leak (water 00:00–05:00, ≥ 4 consecutive), overflow
  (water > 4× expected, ≤ 4 intervals), else unusual.
- `score_one` latency < 5 ms per zone. Pin `scikit-learn==1.5.2`; save with joblib.
- Never read `ground_truth` inside training or the Detector.

### H14 `v3-tier2` — drift, proof, Monte Carlo
- CUSUM per zone × metric on daily residual totals / σ: `S = max(0, S + d/σ − 0.5)`, alarm at S > 5, then reset → `drift`.
  Keep CUSUM state inside `stream()` too.
- `make eval` (`analytics/evaluate.py`): score full history with `score_frame`, write the `anomalies` table and
  `out/scorecard.json` (precision, recall, median detection delay per scenario, false alarms per week). Tune
  contamination 0.01–0.03 and persistence until every scenario is caught and genuine traps stay below `high`.
- `savings_range(...)` exactly as CONTRACTS.md: n = 10,000 seeded samples; excess ~ Normal(observed, validation RMSE),
  events/year ~ Poisson(mean), fix effectiveness ~ Triangular, tariff ~ Uniform(6.75, 7.80), water ~ Uniform(40, 60) ₹/kL;
  return P10/P50/P90 for kWh, L, INR, CO₂ (0.727 kg/kWh). Siddharth calls this for every recommendation.
- `make mc`: 1,000 semesters (18 weeks, daily, NumPy-vectorised) × 3 policies (status quo 3–10 day delay; AI alerts =
  scorecard delay + 1 day; RL = agent delay) → `out/montecarlo.json` in the fixture shape. Under 30 s.

### H18 `v4-freeze` — RL ghost warden (`analytics/rl_agent.py`)
- Environment = Siddharth's `backend.app.game.world.World` + your `Detector.stream()`, on `random_night(seed)`.
- State: alert level per zone (none/review/high), clock bucket (6 × 2 h), warden zone. Actions: walk to zone, act on the
  flagged device with one of 4 actions, wait. Walking cost = `World.distance`. Reward = −₹ wasted per step +
  50 × points from `backend.app.game.rules`.
- Tabular Q-learning (dict of tuples): α 0.1, γ 0.97, ε 1.0 → 0.05 over 15,000 of 20,000 episodes. Under 3 minutes.
- Baselines on 200 held-out seeds: random, greedy, Q-learning. Write `out/rl.json` and `out/ghost_seed{42,7,99,123,2026}.json`
  (fixture shapes). If Q-learning only matches greedy, say so.

## How you coordinate with Siddharth and Aditya

- You give Siddharth: DB (H4), Detector v1 (H6), full Detector + model card (H9), `savings_range` + scorecard +
  montecarlo (H14), rl + ghost files (H18). Post in chat at every merge.
- You need from Siddharth: `World` real by H6–H9 (RL), `random_night` by H14, `rules.py` (reward). Until then use his stubs.
- Before merging any model change, run `make train && make test` — includes Siddharth's `test_night_end_to_end.py`
  (planted fault → `high` alert; genuine trap → no `high` alert).
- Model changes change numbers, never shapes. New output fields = `contract-change` PR approved by Siddharth and Aditya.
- Never edit `backend/` or `frontend/`.

## Definition of done (every PR)
`make data && make train` run on a clean clone in under 90 s; `make test` and `make check` pass; outputs match fixture
shapes; the model card has accuracy numbers; the PR template is filled.
