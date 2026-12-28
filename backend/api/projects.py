from typing import Literal

from pydantic import BaseModel
from fastapi import APIRouter, HTTPException

from backend.api.dependencies import DatabaseConnection
from backend.db import assets, projects
from backend.schemas.projects import AssetPreview, ProjectDetail, ProjectDocument, ProjectInput, ProjectLibrary, ProjectSummary, Title
from backend.services.asset_extraction import extract

router = APIRouter(prefix="/api/projects")


@router.get("", response_model=list[ProjectSummary])
def list_projects(db: DatabaseConnection):
    """list all"""
    return projects.list_projects(db)


@router.post("/asset-preview", response_model=AssetPreview)
def preview_assets(asset: ProjectDocument):
    """preview asset json"""
    try:
        return extract(asset.content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("", response_model=ProjectSummary, status_code=201)
def create_project(project: ProjectInput, db: DatabaseConnection):
    try:
        return projects.create_project(db, project)
    except OSError as exc:
        raise HTTPException(409, "无法保存项目文件，请在设置中检查项目目录和磁盘空间") from exc


@router.get("/{project_id}", response_model=ProjectDetail)
def read_project(project_id: int, db: DatabaseConnection):
    project = projects.get_project(db, project_id)
    if project is None:
        raise HTTPException(404, "项目不存在")
    return project


class ProjectUpdate(BaseModel):
    title: Title


@router.patch("/{project_id}", response_model=ProjectSummary)
def rename_project(project_id: int, change: ProjectUpdate, db: DatabaseConnection):
    if "\0" in change.title:
        raise HTTPException(422, "项目名称无效")
    with db:
        if not db.execute("UPDATE projects SET title=? WHERE id=?", (change.title, project_id)).rowcount:
            raise HTTPException(404, "项目不存在")
        return projects.get_project(db, project_id)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, db: DatabaseConnection):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise HTTPException(404, "项目不存在")
        active = db.execute("""
            SELECT 1 FROM assets WHERE project_id=? AND status IN ('queued','generating')
            UNION ALL SELECT 1 FROM video_tasks WHERE project_id=? AND status IN
              ('queued','uploading','submitting','running','downloading')
            LIMIT 1
        """, (project_id, project_id)).fetchone()
        if active:
            raise HTTPException(409, "项目还有排队或执行中的任务，请先在任务中心处理")
        db.execute("DELETE FROM projects WHERE id=?", (project_id,))


@router.get("/{project_id}/assets", response_model=ProjectLibrary)
def read_assets(project_id: int, db: DatabaseConnection):
    """list assets by project"""
    try:
        library = assets.get_library(db, project_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if library is None:
        raise HTTPException(404, "项目不存在")
    return library


class PromptUpdate(BaseModel):
    prompt: str


@router.patch("/{project_id}/assets/{asset_id}/prompt")
def update_prompt(project_id: int, asset_id: int, change: PromptUpdate, db: DatabaseConnection):
    prompt = change.prompt.strip()
    if not prompt or "\0" in prompt:
        raise HTTPException(422, "请输入有效的生图提示词")
    with db:
        row = db.execute("""
            UPDATE assets SET prompt = ?, updated_at = CURRENT_TIMESTAMP
            WHERE project_id = ? AND id = ? AND status NOT IN ('queued', 'generating')
            RETURNING prompt
        """, (prompt, project_id, asset_id)).fetchone()
        if row is None:
            if db.execute("SELECT 1 FROM assets WHERE project_id = ? AND id = ?", (project_id, asset_id)).fetchone():
                raise HTTPException(409, "请等生图结束后再编辑提示词")
            raise HTTPException(404, "资产不存在")
    return dict(row)


class AssetCreate(BaseModel):
    type: Literal["character", "scene", "prop"]
    name: str
    variant: str | None = None
    prompt: str


@router.post("/{project_id}/assets", status_code=201)
def create_asset(project_id: int, data: AssetCreate, db: DatabaseConnection):
    name, variant, prompt = data.name.strip(), (data.variant or "").strip() or None, data.prompt.strip()
    if not name or not prompt or len(name) > 120 or len(variant or "") > 120 or "\0" in name + (variant or "") + prompt:
        raise HTTPException(422, "请填写资产名称和生图提示词，名称和造型各限 120 字")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise HTTPException(404, "项目不存在")
        if db.execute("""SELECT 1 FROM assets WHERE project_id=? AND asset_type=?
                         AND name=? AND variant IS ?""", (project_id, data.type, name, variant)).fetchone():
            raise HTTPException(409, "同类资产已有相同名称和造型，请修改名称或造型")
        position = db.execute("SELECT COALESCE(MAX(position), -1)+1 FROM assets WHERE project_id=?",
                              (project_id,)).fetchone()[0]
        code = f"MAN-{position+1:04d}"
        asset_id = db.execute("""
            INSERT INTO assets(project_id,asset_code,asset_type,name,variant,prompt,prompt_lines,position)
            VALUES(?,?,?,?,?,?,'[]',?)
        """, (project_id, code, data.type, name, variant, prompt, position)).lastrowid
    return {"id": asset_id, "code": code}
