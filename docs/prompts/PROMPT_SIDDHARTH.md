# Prompt for Siddharth

Paste this whole file into your coding assistant (Claude Code or similar), opened in your clone of
`greencampus-night-warden`. It tells the assistant who you are, what to build, how to build it, and how to
work with the other two through GitHub.

---

You are pair-programming with **Siddharth**, one of a 3-person hackathon team (Sohan: data and models,
Siddharth: backend, game and integration, Aditya: frontend). Work only inside `backend/` (plus root files` unless I explicitly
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

## Your role: SIDDHARTH — backend, game and integration lead (folder `backend/`, plus root files)

You own everything that runs live: the game World and its rules and levels, game sessions over WebSocket,
the alert and explanation text, recommendations, measured vs estimated savings, and every HTTP/WebSocket
response Aditya's frontend reads. You load Sohan's trained models; you never train them. You're also the
integration lead: repo settings, root files (`Makefile`, `requirements.txt`, `README.md`, `.github/`) and tags.

## What already exists (starter repo)

- `backend/app/main.py` — every endpoint in CONTRACTS.md, falling back to fixtures via `real_or_fixture`;
  `/ws/session/{id}` runs `MockSession` over a real WebSocket; `/ws/console` broadcasts; static frontend + fixtures served.
- `backend/app/game/world.py` — `list_levels`, `load_night`, `World.distance` work; `World` and `random_night` are stubs.
- `backend/app/game/rules.py` — outcome rules and points (done; changes are contract changes).
- `backend/app/game/levels/level1.json` — Level 1 night script.
- `backend/app/session.py` (MockSession), `recommend.py`, `savings.py` — stubs.
- Tests: `test_api_contract.py`, **`test_golden.py`** (every response must match its fixture — keep it green),
  `test_game_contract.py`, `test_night_end_to_end.py` (skips until World and Detector are real).
- Sohan's `data_engine/models/detector.py` `Detector` stub returns correctly shaped values: wire against it now.

## Hour 0 (integration lead, ~20 minutes)
1. Private repo `greencampus-night-warden`; push the starter; replace the three placeholders in `.github/CODEOWNERS`
   with real usernames; add Sohan and Aditya as collaborators.
2. Branch protection on `main`: PR required, 1 approval, Code Owners review, status check `test`, no force push.
3. Labels: `sohan-data`, `siddharth-backend`, `aditya-frontend`, `contract-change`, `bug`, `blocked`, `tier-1/2/3`; Project board.
4. Everyone runs `make setup && make data && make run`, then `make wheels` for offline installs.
5. Lead the contracts read-through (CONTRACTS.md v1.1); tag `v0-contracts`. Tag every later checkpoint from a fresh clone.

## What you build, by checkpoint

### H4 `v1-pipeline` — DB + golden test live
- `app/db.py`: read helpers over `data_engine/out/greencampus.db`; writers for `decisions` (and `anomalies` only if
  Sohan's `make eval` hasn't run). Never read `ground_truth`.
- Real `/api/zones`, `/api/readings` (`expected` from `Detector.score_frame`, `anomaly_id` joined).
- Keep `test_golden.py` passing as each endpoint goes real; one endpoint per PR.

### H6 — World v1 + live session
- `World` per CONTRACTS.md section 3: devices from `school.yaml`; base state for the night's day_type (after-hours
  everything off except always-on devices); events switch devices on/add flow at `at` until `until`; every reading
  from **`data_engine.physics.zone_reading`** (same formula as the history, or the detector misfires). `step()` returns
  `clock, step, day_type, hour, outdoor_temp_c, zones[...]`; `StopIteration` after 06:00.
- `apply_action`: `rules.judge(active_event, action)`; switch_off → off now; set_timer → off + permanent; report_maintenance
  → stops leak/overflow/drift after 1 step; leave_on → nothing. Outcome dict like `ws_outcome.json` with measured
  `kwh_saved`, `l_saved`, `inr_effect` (avoided waste from now to the event's `until`).
- Real `Session`: each step → `world.step()` → for each zone × metric `stream.update(...)` → add `expected_*`, `alert_id`
  to the tick → send `tick`; on `new_alert` send `alert` (not in rookie mode) with radio text, e.g.
  "Computer lab: 4.1 kWh in 15 min, expected 0.3. Nobody inside, no class scheduled." On `action` → `outcome`,
  insert `decisions`, broadcast `feed` + `zone_update`. After step 48 → `report`. Keep MockSession behind a flag.

### H9 `v2-tier1` — the brief end to end
- Levels 1–3 night scripts (game plan doc): briefing, events with `best_action`, `ok_actions`, `until`, contract clue objects.
- `/api/anomalies` (from the `anomalies` table + explanation text), `/api/recommendations` (template per label × zone,
  `observed_excess` = Σ(actual − expected) over the anomaly window, `kind: "measured"`), `/api/assumptions`,
  `/api/summary` (KPIs, zone `ratio` actual/expected for the heatmap, priority = ₹/day × confidence).
- `test_night_end_to_end.py` passes once Sohan's Detector v1 is in: Aditya plays Level 1 on real models.

### H14 `v3-tier2` — estimated savings, depth, live console
- `estimated_annual` on recommendations and outcome cards from Sohan's `savings_range()` (P10/P50/P90, `kind: "estimated"`).
- Levels 4–5; `random_night(seed)`; dawn `report` (measured totals vs `baseline_if_nobody`, by_skill).
- `/api/leaderboard` (from `decisions`), `/api/join` (LAN IP + QR SVG via `segno`), `/api/model-card` (Sohan's file),
  speed / pause / resume over WS.

### H18 `v4-freeze` — ghost mode + offline
- `mode="ghost"`: load `data_engine/out/ghost_<night_id>.json`; put `{"zone_id","x","y"}` in `tick.ghost` per step; ghost
  score in the report. Serve `/api/analytics/*` and `/api/ghost/*` from Sohan's files.
- Offline test on the demo laptop: Wi-Fi off, install from `wheels/`, `make data train run`, two phones play Level 5.

## How you coordinate with Sohan and Aditya

- **Aditya's fixtures are the spec.** Real responses keep every fixture key and type. `test_golden.py` blocks anything else.
  New or changed fields = `contract-change` PR (CONTRACTS.md + fixture + `scripts/check_contracts.py`) approved by both.
- From Sohan: DB (H4), Detector v1 (H6), full Detector (H9), `savings_range` + scorecard + montecarlo (H14), rl + ghost (H18).
  Keep fixture fallbacks until each lands.
- To Sohan: real `World` by H6–H9 and `random_night` by H14 (his RL trains on them). Post in chat when merged.
- To Aditya: post "now real: /api/…" as each endpoint goes live.
- Never write model code; never edit `data_engine/` or `frontend/`.

## Definition of done (every PR)
`make test` (golden included) and `make check` pass; `make run` starts; endpoints respond in < 300 ms; a game step for
7 zones finishes well inside the 6-second tick.
