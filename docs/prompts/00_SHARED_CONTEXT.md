# Shared context (included at the top of every role prompt)

## The project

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

## The team (three people, three folders)

| Person | Folder | Owns |
| --- | --- | --- |
| Sohan (data and models) | `data_engine/` | School config, simulator, physics, features, Detector (baseline, robust z, Isolation Forest, CUSUM), training, scorecard, Monte Carlo, RL ghost warden |
| Siddharth (backend, game, integration lead) | `backend/` + root files | Game World + rules + levels, sessions, explanations, recommendations, measured vs estimated savings, every API/WebSocket response, repo admin, tags |
| Aditya (frontend) | `frontend/` | Warden game (PhishVerse engine) and facilities console |

The split is training vs serving: Sohan's work ends in saved model files in `data_engine/out/models/` plus the
`Detector` class; Siddharth's server loads them and never retrains. Full details: the plan doc
"Sohan + Siddharth: models, backend and integration plan" (link in README).

## Non-negotiables for every role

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
