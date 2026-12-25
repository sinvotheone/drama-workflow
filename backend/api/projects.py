from fastapi import APIRouter, HTTPException

from backend.api.dependencies import DatabaseConnection
from backend.db import projects
from backend.schemas.projects import ProjectDetail, ProjectInput, ProjectSummary

router = APIRouter(prefix="/api/projects")


@router.get("", response_model=list[ProjectSummary])
def list_projects(db: DatabaseConnection):
    return projects.list_projects(db)


@router.post("", response_model=ProjectSummary, status_code=201)
def create_project(project: ProjectInput, db: DatabaseConnection):
    return projects.create_project(db, project)


@router.get("/{project_id}", response_model=ProjectDetail)
def read_project(project_id: int, db: DatabaseConnection):
    project = projects.get_project(db, project_id)
    if project is None:
        raise HTTPException(404, "项目不存在")
    return project
