# GreenCampus: Night Warden

A local, offline app that watches a school's electricity and water meters, detects waste with an
anomaly-detection model, recommends specific fixes with estimated savings, and turns it all into a
top-down pixel-art RPG: you are the night warden walking a dark school.

Hackathon brief: EDGE-SW-04 (GreenCampus — Predictive Resource Consumption and Optimisation).

## Run it (offline)

```bash
make setup      # once, while you still have internet: creates .venv and installs requirements
make data       # generates data_engine/out/greencampus.db (history + ground truth)
make train      # trains the detector models into data_engine/out/models/
make run        # starts the server on http://localhost:8000
```

- Warden game: http://localhost:8000/ (phones on the same hotspot: http://<laptop-ip>:8000/)
- Facilities console: http://localhost:8000/console.html
- Mock mode (no backend needed, reads `contracts/fixtures/`): add `?mock=1` to either URL.

`make test` runs every test. `make check` validates fixtures against the contracts.

## Who owns what

| Folder | Owner | What lives there |
| --- | --- | --- |
| `data_engine/` | Sohan (data and models) | School config, simulator, physics, features, Detector (baseline, robust z, Isolation Forest, CUSUM), training, scorecard, Monte Carlo, RL |
| `backend/` | Siddharth (backend, game, integration lead) | FastAPI server, game World + rules + levels, sessions, explanations, recommendations, savings, repo admin |
| `frontend/` | Aditya (frontend) | Warden game (PhishVerse engine) and the facilities console |
| `contracts/` | All three (changes need the other two's approval) | Database schema, Python interfaces, API and WebSocket shapes, fixtures |
| `docs/` | All three | Workflow, prompts |

Model pipeline (Sohan): `make data` → `make train` → `make eval` → `make mc` → `make rl` (or `make all-models`).

Read `docs/TEAM_WORKFLOW.md` before your first commit, then your prompt in `docs/prompts/` (PROMPT_SOHAN.md, PROMPT_SIDDHARTH.md, PROMPT_ADITYA.md).

Master document (plan, architecture, roles, timeline): https://claude.ai/artifact/F3pnswvPLKbWRfJDLjDoJs
Game design: https://claude.ai/artifact/NTm3pohfsGC6BBqKZwFpqQ
Models, backend and integration plan (Sohan + Siddharth): https://claude.ai/artifact/8n4ydxk6SMxNBYtkL6pBuQ
