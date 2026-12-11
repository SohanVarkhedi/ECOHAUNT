# GreenCampus website: integration notes

This folder is the main website. It goes into `frontend/` in the repo. **Don't touch `frontend/game/`** (Aditya's game) or **`frontend/js/net.js`** (the shared network file). This package doesn't include either.

## What's in here

| File | What it is |
|---|---|
| `index.html` | Scroll story (warden, ghosts, meter room, torch), then the chalkboard welcome with the campus plan taped up and chalk notes on this week's biggest leaks, last night's KPIs and links |
| `solution.html` | A chalk lesson that pins and draws seven steps as you scroll (snaps to each step), then the five test scenarios, architecture and honest numbers |
| `play.html` | Game iframe (`game/index.html`) plus live dashboard (HUD, zones, trend chart, alerts) and the dawn report |
| `results.html` | Dashboard: zone readings vs expected (+ forecast toggle), detected problems, a recommendation for each with measured vs estimated savings and assumptions, test-scenario results, compact evidence (ablation, Monte Carlo, RL), model card |
| `css/site.css` | Chalkboard design tokens, fonts, nav, chalk buttons, chalk-outlined areas |
| `css/story.css` | Story and welcome map (index only) |
| `css/pages.css` | Solution, Play and Results |
| `js/site.js` | Nav and footer, the animated chalkboard background (dust, smudges, doodles that draw and erase), chalk SVG filters, eraser page transition, Lenis + ScrollTrigger, reveals |
| `js/data.js` | **The only data layer.** Calls the backend and normalises the response. No demo fallback: on failure a getter returns an empty, zero/[]-valued skeleton tagged `_source:"none"` |
| `js/charts.js` | Chart.js theme (CVD-checked colours) and helpers |
| `js/story.js`, `js/solution.js`, `js/play.js`, `js/results.js` | One script per page |
| `vendor/` | GSAP 3.15 + ScrollTrigger, Lenis 1.3, Chart.js 4.6 (local, so it works offline) |
| `fonts/` | Cabin Sketch, Hanken Grotesk, Azeret Mono, plus Mukta for the ₹ sign (local woff2) |
| `assets/story/` | Cut-out story sprites and backgrounds (webp) |
| `assets/map/campus.webp` | Aditya's campus map (welcome page and the Play placeholder) |

Everything works offline: no CDN, no Google Fonts, no external requests.

## Steps to merge (on the `sohan` branch)

1. Copy everything here into `frontend/`. **Replace** the old placeholder `frontend/index.html`. Keep `frontend/js/net.js` and `frontend/game/` as they are. `frontend/console.html` can stay or be deleted.
2. Make sure FastAPI serves `frontend/` at `/` (it already does) and that `.webp` and `.woff2` files are served with the right MIME types (Starlette's StaticFiles handles both).
3. Run `run_demo.bat`, open `http://localhost:8000/` and click through all four pages.
4. On each data panel, check the chip in its corner: **"Live data"** means the backend answered and the normaliser worked; **"No data"** means it didn't (network error, or nothing usable in the response). There is no demo fallback: a panel either shows real backend numbers or an explicit "No data, start the backend with run_demo.bat" empty state. For any panel showing "No data" while the backend is running, fix that getter's normaliser in `js/data.js` (see below). Don't change the pages.

## Endpoint → normaliser checklist (`js/data.js`, `GC.api.*`)

Each getter accepts several key spellings. If a live response still comes back as `_source:"none"` (empty state) with the backend running, compare the real response with `contracts/CONTRACTS.md` (v1.5) and adjust that one normaliser.

| Getter | Endpoint | Fields the page needs (after normalising) |
|---|---|---|
| `summary()` | `/api/summary` | `kpis.{inr_wasted_today,kwh_today,l_today,open_alerts,inr_saved}`, `zones[].{zone_id,status,ratio}` |
| `readings(z,m)` | `/api/readings?zone_id=&metric=` | `points[].{ts,actual,expected,lo,hi,flag}` (lo/hi default to ±20% of expected) |
| `anomalies()` | `/api/anomalies` | incidents: `{zone_id,metric,label,confidence,start,end,excess,explanation}` |
| `recommendations()` | `/api/recommendations` | `{zone_id,label,title,detail,observed_excess.inr,estimated_annual.inr}` |
| `assumptions()` | `/api/assumptions` | `{key,label,value,unit,basis}` |
| `scorecard()` | `/api/analytics/scorecard` | `scenarios[]` (precision, recall, delay, `iforest_hit_rate`), `ablation` (4 variants: recall per label + `false_alarms`), `genuine_high` |
| `montecarlo()` | `/api/analytics/montecarlo` | `policies[].{policy,p10,p50,p90}` (or nested under `inr`), `top_incidents[].estimated_annual_inr.{p10,p50,p90}`, `p_ai_beats_status_quo` |
| `rl()` | `/api/analytics/rl` | `learning_curve[].{episode,avg_reward}`, held-out `policies` (random / greedy_threshold / q_learning with reward, inr_saved, points), `episodes` |
| `ghost(id)` | `/api/ghost/{night_id}` | `path[].zone_id`, `actions[].{device_id,action}`, `score.{points,inr_saved}` |
| `comparison(id)` | `/api/results/comparison?night_id=` | rows for rookie / assisted / ai_warden with `inr_saved`, `points` |
| `forecast()` | `/api/forecast` | `zones[].{zone_id,metric,unit,points[].{ts,expected,p10,p90},total}` |
| `modelCard()` | `/api/model-card` | `baseline.per_zone[].{zone_id,metric,cv_rmse,nmbe,passes_g14}`, `baseline.features`, `robust_z.threshold` |

Two fields the Results page shows that may not be in the backend yet. **Ask Sohan before adding them:**
- `scorecard.scenarios[].iforest_hit_rate` (share of flagged readings Isolation Forest confirms), plus `genuine_high` and `genuine_total`.
- held-out `policies` block in `rl.json` (random, greedy_threshold, q_learning).

## Game ↔ website (already implemented by `game/js/link.js`)

`play.html` loads `game/index.html` in an iframe and listens for:
```js
window.parent.postMessage({ source: "greencampus-game", msg }, "*")   // msg.type: ready | tick | alert | outcome | report
```
Shapes are the WebSocket shapes in CONTRACTS.md (`ws_tick`, `ws_alert`, `ws_outcome`, `ws_report`). The query string is passed through, so `play.html?mock=1` or `?seed=42` reach the game. There is no local simulator: if `game/index.html` is missing, or it doesn't send a `ready` message within a few seconds, the page shows the "No data, start the backend with run_demo.bat" empty state instead.

Smooth scrolling (Lenis) is **off** on `play.html` on purpose: Lenis disables pointer events on iframes while smoothing. Don't turn it on there.

## Quality floor already handled
- Responsive down to 390 px wide, with no sideways overflow. On narrow screens the story pans across each scene.
- `prefers-reduced-motion`: the story becomes three still panels, no pinning, no smooth scroll.
- Keyboard: skip link, visible focus ring, focusable map ghosts with tooltips, chart data tables under key charts.
- Chart colours: baseline / rule / AI series (#DB6C8E, #B88F22, #3AA3C2) pass the colour-blind separation check on the chalkboard surface #1E2B26; status always has an icon and a label, never colour alone.

## Commit rule
Commits are authored by the team member only. No "Co-Authored-By", no "Generated with", no AI names.
