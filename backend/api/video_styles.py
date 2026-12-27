import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.api.dependencies import DatabaseConnection

router = APIRouter(prefix="/api/settings/video-styles")


class StyleInput(BaseModel):
    name: str
    prompt: str


class Selection(BaseModel):
    id: int | None


@router.get("")
def list_styles(db: DatabaseConnection):
    return [dict(row) for row in db.execute("SELECT * FROM video_styles ORDER BY id")]


@router.get("/active")
def active_style(db: DatabaseConnection):
    row = db.execute("SELECT * FROM video_styles WHERE active=1").fetchone()
    return dict(row) if row else None


@router.put("/active")
def select_style(data: Selection, db: DatabaseConnection):
    with db:
        db.execute("UPDATE video_styles SET active=0 WHERE active=1")
        if data.id is not None:
            if not db.execute("UPDATE video_styles SET active=1 WHERE id=?", (data.id,)).rowcount:
                raise HTTPException(404, "风格不存在")
    return list_styles(db)


def save(db, data, style_id=None):
    name, prompt = data.name.strip(), data.prompt.strip()
    if not name or not prompt or len(name) > 100 or "\0" in name + prompt:
        raise HTTPException(422, "请填写风格名称和提示词，名称最多 100 字")
    try:
        with db:
            if style_id is None:
                db.execute("INSERT INTO video_styles(name, prompt) VALUES(?, ?)", (name, prompt))
            elif not db.execute("UPDATE video_styles SET name=?, prompt=? WHERE id=?",
                                (name, prompt, style_id)).rowcount:
                raise HTTPException(404, "风格不存在")
    except sqlite3.IntegrityError:
        raise HTTPException(409, "风格名称已存在") from None
    return list_styles(db)


@router.post("", status_code=201)
def create_style(data: StyleInput, db: DatabaseConnection):
    return save(db, data)


@router.put("/{style_id}")
def edit_style(style_id: int, data: StyleInput, db: DatabaseConnection):
    return save(db, data, style_id)


@router.delete("/{style_id}")
def delete_style(style_id: int, db: DatabaseConnection):
    with db:
        if not db.execute("DELETE FROM video_styles WHERE id=?", (style_id,)).rowcount:
            raise HTTPException(404, "风格不存在")
    return list_styles(db)
