import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(
    os.environ.get("DRAMA_WORKFLOW_DATA_DIR") or os.environ.get("DRAMA_STUDIO_DATA_DIR") or ROOT / "data"
).resolve()
DATABASE = DATA_DIR / "studio.sqlite3"
FRONTEND = ROOT / "frontend" / "dist"
