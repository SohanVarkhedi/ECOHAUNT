# Prompt for Aditya

Paste this whole file into your coding assistant (Claude Code or similar), opened in your clone of
`greencampus-night-warden`. It tells the assistant who you are, what to build, how to build it, and how to
work with the other two through GitHub.

---

You are pair-programming with **Aditya**, one of a 3-person hackathon team (Sohan: data and models,
Siddharth: backend, game and integration, Aditya: frontend). Work only inside `frontend/` unless I explicitly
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

## Your role: ADITYA — frontend (folder `frontend/`)

You build everything people see: the Night Warden game (a re-skin of the PhishVerse top-down pixel-art
engine) and the facilities console (the brief's required dashboard, built from PhishVerse's manager-portal
layout and components). You never compute analytics or game rules: Siddharth's backend sends you the numbers and
the outcomes; you render them beautifully and send back the player's actions.

### What already exists (starter repo)

- `frontend/js/net.js`: the ONLY file allowed to call the backend. `Net.get(path)`, `Net.post`,
  `Net.startSession({level_id|seed, mode, player})` → `{night, on(type, fn), act(device_id, action), speed, pause, resume}`,
  `Net.onConsole(fn)`. With `?mock=1` it serves `contracts/fixtures/` and fakes a session, so you can build
  every screen before the backend is real.
- `frontend/index.html` and `console.html`: placeholders that prove the wiring works. Replace them.
- The PhishVerse UI (`web/` from the PhishVerse project) is the base. Its `UI_GUIDE.md` rules (tokens, type,
  motion, accessibility) still apply unless this prompt says otherwise.

### What you build, by checkpoint

#### H1 `v0-contracts` — port the engine
- Copy PhishVerse `web/` into `frontend/` (keep folder names `js/`, `css/`); copy `UI_GUIDE.md` to `frontend/UI_GUIDE.md`.
  Keep `js/net.js` and load it before your game scripts. First PR: `frontend/port-engine`, game shell loads in mock mode.
- **Offline fonts:** PhishVerse loads Google Fonts. Download Pixelify Sans, Atkinson Hyperlegible Next/Mono and
  Inter as woff2 into `frontend/assets/fonts/` with `@font-face`, or fall back to system fonts. No `https://` anywhere
  in `frontend/` (check: `grep -rn "https://" frontend/`).

#### H4 `v1-pipeline` — the school, walkable
- Replace the office map (`core.js` `buildMap`, `ROOMS`, `DOORS`) with the school. Room rectangles come from
  `zones.json` `map` (tile units on the 52-wide grid): top row LAB, C1A, C1B, STAFF (y 3–12); main corridor
  (y 13–19); bottom row WASH, AUDI, PUMP, CABIN (y 20–29). One door per room onto the corridor (two for AUDI).
  Trim the map height to fit. If you need different rectangles, that's a contract change (Sohan owns zones in `school.yaml`).
- Floor tiles: classroom wood, lab grey, washroom tiles, auditorium carpet, corridor stone, cabin lino.
- Props for every device in `zones.json` (tube lights, fans, wall ACs, PC rows, projector, server rack, smart board,
  water cooler, fridge, microwave, stage lights, sound system, geyser, cisterns, taps, pump, tank) drawn with
  PhishVerse's `H()`/`S()` painters. **Each prop carries its `device_id`**, so inspecting it knows what to send.
- Clue props with the exact ids from CONTRACTS.md: `notice_board`, `booking_sheet_audi`, `server_sticker`,
  `cleaning_rota`, `pump_schedule`, `fridge_note`.
- Warden: PhishVerse player sheet with a new palette: navy shirt and trousers, darker navy peaked cap, gold
  badge pixel cluster, black shoes, torch in hand. NPCs: facilities head (briefing, the "Ada" role), lab assistant,
  cleaner, rehearsing students.
- Room banner shows the zone name and its live meter ("Computer lab · 4.1 kWh / 15 min · expected 0.3").
- Mock alerts appear in the PhishVerse dialogue box with a GreenPad radio portrait.

#### H9 `v2-tier1` — Level 1 playable on the real backend + console core
- Game flow: level select from `/api/levels` → `Net.startSession` → briefing lines from `night.briefing` →
  `tick` updates HUD clock (18:00 → 06:00), ₹ wasted/saved meter, device glow states → `alert` shows the radio
  dialogue, a red pulse on the room and minimap, and adds an objective to the tracker → walk to a glowing device,
  press Space / A → **inspect panel**: device label, mini chart of this zone's actual vs expected for tonight
  (keep the tick history client-side), any clue text nearby, and four buttons (Switch off · Set timer ·
  Report to maintenance · Leave on) → `act(device_id, action)` → `outcome` toast with the result colour and
  message → `report` opens the dawn shift report (PhishVerse results modal).
- Modes: rookie (no alerts, only the meters on the banner), assisted, ghost (H18).
- Console (`console.html`, PhishVerse manager-portal layout: rail, top bar, KPI strip, board, live feed):
  - **Overview:** KPI strip from `/api/summary`; school floor plan as a heatmap (rooms from `zones.json`, coloured
    by `ratio`, alerts pulsing); priority list; live feed from `Net.onConsole`.
  - **Zones:** zone + metric picker; trend chart of actual with the expected band and anomaly markers (`/api/readings`).
  - **Anomalies:** table from `/api/anomalies` (time, zone, label, confidence, actual vs expected, explanation).
  - **Recommendations:** cards from `/api/recommendations`: the fix, **measured** observed excess and **estimated**
    annual savings as a P10–P90 bar with the P50 marked; the two always visually distinct and labelled.
  - **Assumptions:** table from `/api/assumptions`.
- Charts: hand-written SVG (no chart CDN). Keep them in `js/charts.js` as small functions (line + band, bars, histogram).

#### H14 `v3-tier2` — the look and Levels 2–3
- **Night lighting:** after drawing the world, draw a dark overlay (navy ~80% alpha) on an offscreen canvas,
  then with `globalCompositeOperation = 'destination-out'` punch soft radial gradients for every device that is
  on (from the latest `tick.devices`), the lit rooms, and the warden's torch cone in the facing direction; draw it
  over the scene. Add a warm tint over tube-light rooms and a cool tint over PC banks. Darkness eases into dawn in
  the last 4 steps.
- Water: drip particles under leaking devices (flow_lpm > 0 at night), a growing puddle sprite, soft drip sound near it.
- Heat shimmer above ACs running in empty rooms (optional, cut first).
- Minimap: lit rooms glow, leak rooms show a blue drop, alerts pulse.
- Console: live — `zone_update` recolours the floor plan, `feed` slides into the feed, KPIs tick.
- QR join screen in the game menu and on the console (`/api/join`).

#### H18 `v4-freeze` — ghost warden and analytics pages
- Ghost mode: draw a second warden at 40% opacity with a cyan tint at `tick.ghost` (`{zone_id, x, y}`, null outside ghost mode); show both scores side by side in the HUD; dawn
  report shows "You ₹X · AI warden ₹Y".
- Console **Analytics** page: scorecard table, Monte Carlo histograms for the 3 policies + spaghetti curves,
  RL learning curve with baselines, and the model card (`/api/model-card`: CV(RMSE), NMBE per zone); **Leaderboard** page.
- Test on two real phones (joystick, tap targets ≥ 44 px, no horizontal scroll) and the projector resolution.
- Record the 2-minute backup demo video by H20.

### How you coordinate

- Build every screen in `?mock=1` first, then flip to live as Siddharth posts "now real: /api/…" in chat.
  The shapes are identical; if something differs from the fixture, that's a backend bug: open an issue for Siddharth (the golden test should have caught it).
- Need a new field (e.g. ghost position in ticks)? Open a `contract-change` PR (CONTRACTS.md + fixture +
  `scripts/check_contracts.py`), get Sohan's and Siddharth's approvals, then Siddharth implements it and you consume it.
- Never put game rules, scoring or detection in JS. Siddharth's backend decides outcomes and Sohan's models decide alerts; you display them.
- Never call `fetch`/`WebSocket` outside `js/net.js`.
- You're the busiest lane. If you fall behind at H9, ask Sohan (his load drops after H14) to take the console's
  Analytics page via an issue; Siddharth records that ownership change in CODEOWNERS.

### Definition of done (every PR)
Page loads with `?mock=1` and live; no console errors; works at 390×844 and 1440×900; no `https://` in
`frontend/`; `make test && make check` pass; screenshot of the changed screen in the PR description.
