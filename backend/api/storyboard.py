import json
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.api.dependencies import DatabaseConnection
from backend.services.storyboard import parse, references, sections

router = APIRouter(prefix="/api/projects/{project_id}/storyboard")


@router.get("")
def storyboard(project_id: int, db: DatabaseConnection):
    project = db.execute("""
        SELECT title, storyboard_name, storyboard_content FROM projects
        JOIN project_documents ON project_id = id WHERE id = ?
    """, (project_id,)).fetchone()
    if not project:
        raise HTTPException(404, "项目不存在")
    assets = [dict(row) for row in db.execute("""
        SELECT id, asset_code AS code, asset_type AS type, name, variant, image_path
        FROM assets WHERE project_id = ? AND asset_type IN ('character', 'scene') ORDER BY position
    """, (project_id,))]
    choices = {(pos, kind, label): json.loads(ids) for pos, kind, label, ids in db.execute("""
        SELECT position, kind, label, asset_ids FROM storyboard_choices WHERE project_id = ?
    """, (project_id,))}
    blocks = parse(project["storyboard_content"], assets, choices)
    return dict(title=project["title"], filename=project["storyboard_name"], assets=assets,
                blocks=blocks, fallback=None if blocks else project["storyboard_content"])


class Choice(BaseModel):
    kind: Literal["character", "scene", "extra"]
    label: str
    ids: list[int] | None


@router.put("/{position}/reference")
def save_choice(project_id: int, position: int, choice: Choice, db: DatabaseConnection):
    row = db.execute("SELECT storyboard_content FROM project_documents WHERE project_id = ?",
                     (project_id,)).fetchone()
    content = next((body for pos, _, body in sections(row[0]) if pos == position), None) if row else None
    if content is None:
        raise HTTPException(404, "分镜不存在")
    if (choice.kind, choice.label) not in references(content):
        raise HTTPException(404, "分镜引用不存在")
    kind = "scene" if choice.kind == "scene" else "character"
    allowed = {r[0] for r in db.execute("SELECT id FROM assets WHERE project_id = ? AND asset_type = ?",
                                        (project_id, kind))}
    key = (project_id, position, choice.kind, choice.label)
    with db:
        if choice.ids is None:
            db.execute("""
                DELETE FROM storyboard_choices WHERE project_id = ? AND position = ? AND kind = ? AND label = ?
            """, key)
        else:
            ids = list(dict.fromkeys(choice.ids))
            if not allowed.issuperset(ids):
                raise HTTPException(422, "参考资产类型或所属项目不匹配")
            db.execute("""
                INSERT OR REPLACE INTO storyboard_choices (project_id, position, kind, label, asset_ids)
                VALUES (?, ?, ?, ?, ?)
            """, (*key, json.dumps(ids)))
    return {"ok": True}
