import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("DRAMA_STUDIO_DATA_DIR") or ROOT / "data")
DATABASE = DATA_DIR / "studio.sqlite3"
FRONTEND = ROOT / "frontend" / "dist"
DEFAULT_REWRITE_PROMPT = ROOT / "docs" / "小说转剧本-工作台版.txt"
