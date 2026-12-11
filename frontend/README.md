# frontend (owner: Frontend)

- `index.html` — warden game (port the PhishVerse `web/` game shell, engine and HUD here).
- `console.html` — facilities console (port the PhishVerse manager-portal layout and components here).
- `js/net.js` — the only file that calls the backend. Never call `fetch` or `WebSocket` anywhere else.
- `css/`, `assets/` — tokens/components from PhishVerse, sprites drawn in code.

Mock mode: open `http://localhost:8000/?mock=1` (backend running, fixtures served at `/fixtures/`),
so the UI can be built before the real detector exists.
