from fastapi import APIRouter, HTTPException

from backend.api.dependencies import DatabaseConnection
from backend.db import assets, projects
from backend.schemas.projects import AssetPreview, ProjectDetail, ProjectDocument, ProjectInput, ProjectLibrary, ProjectSummary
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
