from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "contracts" / "fixtures"
OUT = ROOT / "data_engine" / "out"
DB_PATH = OUT / "greencampus.db"
FRONTEND = ROOT / "frontend"
SECONDS_PER_STEP = 6.0
VERSION = "1.0"
