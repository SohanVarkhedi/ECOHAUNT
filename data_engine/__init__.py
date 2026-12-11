"""data_engine: owned by Sohan (data and models). School config, simulator, physics, features, models, analytics."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
DB_PATH = OUT / "greencampus.db"
CONFIG = ROOT / "config" / "school.yaml"
MODELS = OUT / "models"
CONTRACTS = ROOT.parent / "contracts"
ARTIFACTS = ROOT / "artifacts"  # small, tracked, pre-computed outputs (unlike out/, gitignored)
