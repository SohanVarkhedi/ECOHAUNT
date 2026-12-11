"""Reset live demo state (active sessions, recorded decisions, and leaderboard) for a clean judge demo.

Usage (from repo root):
    .venv\\Scripts\\python backend/scripts/reset_demo.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import db  # noqa: E402
from backend.app import session as sessions  # noqa: E402
from backend.app.config import DB_PATH  # noqa: E402


def reset_demo(db_path: Path | None = None) -> dict[str, int]:
    """Clear active in-memory sessions and all rows in the SQLite decisions table."""
    cleared_sessions = len(sessions.SESSIONS)
    sessions.SESSIONS.clear()
    deleted_decisions = db.clear_decisions(db_path=db_path or DB_PATH)
    return {"sessions_cleared": cleared_sessions, "decisions_deleted": deleted_decisions}


def main() -> int:
    stats = reset_demo()
    print(
        f"Demo reset complete: cleared {stats['sessions_cleared']} active session(s) "
        f"and {stats['decisions_deleted']} decision row(s) (leaderboard & human comparison runs cleared)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
