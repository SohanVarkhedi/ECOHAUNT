"""Reset live demo state (active sessions, recorded decisions, and leaderboard) for a clean judge demo.

Calls POST http://127.0.0.1:<PORT>/api/admin/reset when the server is running so both in-memory
SESSIONS and SQLite decisions are cleared. Falls back to clearing SQLite decisions directly if the
server is not running.

Usage (from repo root):
    .venv\\Scripts\\python backend/scripts/reset_demo.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import db  # noqa: E402
from backend.app.config import DB_PATH  # noqa: E402


def reset_demo(
    db_path: Path | None = None,
    server_url: str | None = None,
    timeout: float = 3.0,
) -> dict[str, int | str]:
    """Call POST /api/admin/reset on the running local server, or clear DB directly if offline."""
    port = os.environ.get("PORT", "8000")
    url = server_url or f"http://127.0.0.1:{port}/api/admin/reset"
    try:
        with httpx.Client(trust_env=False, timeout=timeout) as client:
            r = client.post(url)
            r.raise_for_status()
            data = r.json()
        return {
            "mode": "server",
            "sessions_cleared": int(data.get("sessions_cleared", 0)),
            "decisions_deleted": int(data.get("decisions_deleted", 0)),
        }
    except (httpx.HTTPError, OSError):
        deleted = db.clear_decisions(db_path=db_path or DB_PATH)
        return {
            "mode": "db_only",
            "sessions_cleared": 0,
            "decisions_deleted": deleted,
        }


def main() -> int:
    stats = reset_demo()
    if stats["mode"] == "server":
        print(
            f"Demo reset via running server: cleared {stats['sessions_cleared']} active session(s) "
            f"and {stats['decisions_deleted']} decision row(s)."
        )
    else:
        print(
            f"Server not running; cleared {stats['decisions_deleted']} decision row(s) directly from DB."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
