import json
import sqlite3
from collections import Counter

from backend.schemas.projects import AssetPreview
from backend.services.asset_extraction import extract


def import_assets(db: sqlite3.Connection, project_id: int, source: str, cached: str | None = None):
    """解析md 批量导入asset"""
    # Caller owns the transaction for the project and all its documents.
    if cached is not None:
        preview = AssetPreview.model_validate_json(cached)
    else:
        try:
            preview = AssetPreview.model_validate(extract(source))
        except ValueError as exc:
            # Older projects and direct API imports can contain unsupported documents.
            db.execute("UPDATE project_documents SET asset_error = ? WHERE project_id = ?",
                       (str(exc), project_id))
            return
    db.executemany("""
        INSERT INTO assets (project_id, asset_code, asset_type, name, variant, prompt, prompt_lines, position)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, ((project_id, item.code, item.type, item.name, item.variant, item.prompt,
           json.dumps(item.prompt_lines), pos) for pos, item in enumerate(preview.assets)))


def get_library(db: sqlite3.Connection, project_id: int):
    """联查当前项目的资产以及数量统计"""
    project = db.execute("""
        SELECT title, asset_error FROM projects JOIN project_documents ON project_id = id WHERE id = ?
    """, (project_id,)).fetchone()
    if project is None:
        return None
    rows = db.execute("""
        SELECT id, asset_code AS code, asset_type AS type, name, variant, prompt, prompt_lines,
               image_path, audio_path, audio_seconds, status, generation_error
        FROM assets WHERE project_id = ? ORDER BY position
    """, (project_id,))
    assets = [dict(row) | {"prompt_lines": json.loads(row["prompt_lines"])} for row in rows]
    counts = Counter(item["type"] for item in assets)
    characters = {item["code"].partition("-V")[0] for item in assets
                  if item["type"] == "character" and not item["code"].startswith("MAN-")}
    imported = {item["name"] for item in assets
                if item["type"] == "character" and not item["code"].startswith("MAN-")}
    manual = {item["name"] for item in assets if item["type"] == "character"} - imported
    return {
        "title": project["title"], "assets": assets, "character_count": len(characters) + len(manual), "asset_error": project["asset_error"],
        "counts": {kind: counts[kind] for kind in ("scene", "prop", "character")},
    }
