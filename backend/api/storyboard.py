import json
import re
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.api.dependencies import DatabaseConnection
from backend.services.storyboard import parse, references, sections

router = APIRouter(prefix="/api/projects/{project_id}/storyboard")


@router.post("", status_code=201)
def create_block(project_id: int, db: DatabaseConnection):
    row = db.execute("SELECT storyboard_content FROM project_documents WHERE project_id=?",
                     (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "项目不存在")
    source = row["storyboard_content"].rstrip()
    numbers = [int(match.group(1)) for _, heading, _ in sections(source)
               if (match := re.search(r"区块\s*(\d+)", heading[1]))]
    number = max(numbers, default=0) + 1
    title = f"区块{number}（手动新增）"
    addition = f"## {title}\n"
    updated = f"{source}\n\n{addition}" if source else addition
    position = sum(1 for _ in sections(updated)) - 1
    with db:
        db.execute("UPDATE project_documents SET storyboard_content=? WHERE project_id=?",
                   (updated, project_id))
    return {"position": position, "title": title}


@router.get("")
def storyboard(project_id: int, db: DatabaseConnection):
    project = db.execute("""
        SELECT title, storyboard_name, storyboard_content FROM projects
        JOIN project_documents ON project_id = id WHERE id = ?
    """, (project_id,)).fetchone()
    if not project:
        raise HTTPException(404, "项目不存在")
    assets = [dict(row) for row in db.execute("""
        SELECT id, asset_code AS code, asset_type AS type, name, variant, image_path, audio_path, audio_seconds
        FROM assets WHERE project_id = ? ORDER BY position
    """, (project_id,))]
    choices = {(pos, kind, label): json.loads(ids) for pos, kind, label, ids in db.execute("""
        SELECT position, kind, label, asset_ids FROM storyboard_choices WHERE project_id = ? ORDER BY rowid
    """, (project_id,))}
    prompts = dict(db.execute("SELECT position, content FROM storyboard_prompts WHERE project_id=?", (project_id,)))
    blocks = parse(project["storyboard_content"], assets, choices, prompts)
    return dict(title=project["title"], filename=project["storyboard_name"], assets=assets,
                blocks=blocks, fallback=None if blocks else project["storyboard_content"])


def original_block(db, project_id, position):
    row = db.execute("SELECT storyboard_content FROM project_documents WHERE project_id=?",
                     (project_id,)).fetchone()
    content = next((body for pos, _, body in sections(row[0]) if pos == position), None) if row else None
    if content is None:
        raise HTTPException(404, "分镜不存在")
    return content


class Prompt(BaseModel):
    content: str | None


@router.put("/{position}/prompt")
def save_prompt(project_id: int, position: int, change: Prompt, db: DatabaseConnection):
    original = original_block(db, project_id, position)
    content = original if change.content is None else change.content.strip()
    if change.content is not None and (not content or "\0" in content or next(sections(content), None)):
        raise HTTPException(422, "请输入分镜正文，不要包含区块标题")
    with db:
        if content == original:
            db.execute("DELETE FROM storyboard_prompts WHERE project_id=? AND position=?", (project_id, position))
        else:
            db.execute("INSERT OR REPLACE INTO storyboard_prompts VALUES(?,?,?)", (project_id, position, content))
    return {"ok": True}


class Choice(BaseModel):
    kind: Literal["character", "scene", "extra", "custom"]
    label: str
    ids: list[int] | None
    previous_label: str | None = None


@router.put("/{position}/reference")
def save_choice(project_id: int, position: int, choice: Choice, db: DatabaseConnection):
    original = original_block(db, project_id, position)
    custom = choice.kind == "custom"
    label = choice.label.strip()
    key = (project_id, position, choice.kind, label)
    ids = list(dict.fromkeys(choice.ids or []))
    with db:
        db.execute("BEGIN IMMEDIATE")
        if custom:
            if not label or len(label) > 120 or any(c in label for c in "\n\r\0"):
                raise HTTPException(422, "请填写有效的参考名称，最多 120 字")
            if choice.ids == []:
                raise HTTPException(422, "请至少选择一项资产")
            existing = {row[0] for row in db.execute("""
                SELECT label FROM storyboard_choices WHERE project_id=? AND position=? AND kind='custom'
            """, (project_id, position))}
            if choice.previous_label is not None and choice.previous_label not in existing:
                raise HTTPException(404, "参考素材不存在")
            if choice.ids is not None and label != choice.previous_label and label in existing:
                raise HTTPException(409, "本分镜已有同名自定义参考")
            allowed = {r[0] for r in db.execute("SELECT id FROM assets WHERE project_id=?", (project_id,))}
        else:
            row = db.execute("SELECT content FROM storyboard_prompts WHERE project_id=? AND position=?",
                             (project_id, position)).fetchone()
            if (choice.kind, label) not in references(row[0] if row else original):
                raise HTTPException(404, "分镜引用不存在")
            kind = "scene" if choice.kind == "scene" else "character"
            allowed = {r[0] for r in db.execute("SELECT id FROM assets WHERE project_id=? AND asset_type=?",
                                                (project_id, kind))}
        if not allowed.issuperset(ids):
            raise HTTPException(422, "参考资产类型或所属项目不匹配")
        if choice.ids is None:
            db.execute("DELETE FROM storyboard_choices WHERE project_id=? AND position=? AND kind=? AND label=?", key)
        elif custom and choice.previous_label is not None:
            db.execute("""UPDATE storyboard_choices SET label=?, asset_ids=?
                          WHERE project_id=? AND position=? AND kind='custom' AND label=?""",
                       (label, json.dumps(ids), project_id, position, choice.previous_label))
        else:
            db.execute("INSERT OR REPLACE INTO storyboard_choices VALUES(?,?,?,?,?)", (*key, json.dumps(ids)))
    return {"ok": True}
