from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from backend.api.dependencies import DatabaseConnection
from backend.db import projects as project_db
from backend.schemas.projects import (
    MAX_NOVEL_BYTES, ChapterLayout, NovelPreview, ProjectDetail, ProjectInput, ProjectSummary,
)
from backend.services.novel_import import preview_novel, validate_chapters

router = APIRouter(prefix="/api/projects")


@router.get("", response_model=list[ProjectSummary])
def list_projects(db: DatabaseConnection):
    return project_db.list_projects(db)


@router.post("/preview", response_model=NovelPreview)
async def preview(request: Request):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_NOVEL_BYTES:
            raise HTTPException(413, "TXT 文件大小不能超过 16 MB")
        data.extend(chunk)
    try:
        return await run_in_threadpool(preview_novel, bytes(data))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("", response_model=ProjectSummary, status_code=201)
def create_project(project: ProjectInput, db: DatabaseConnection):
    try:
        char_count = validate_chapters(project.source, project.chapters)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

    return project_db.create_project(
        db, title=project.title, source_name=project.source_name, encoding=project.encoding,
        source=project.source, char_count=char_count,
        chapters=[(chapter.title, chapter.start_line, chapter.end_line) for chapter in project.chapters],
    )


@router.get("/{project_id}", response_model=ProjectDetail)
def read_project(project_id: int, db: DatabaseConnection):
    project = project_db.get_project(db, project_id)
    if project is None:
        raise HTTPException(404, "项目不存在")
    return project


@router.put("/{project_id}/chapters", response_model=ProjectDetail)
def save_chapters(project_id: int, layout: ChapterLayout, db: DatabaseConnection):
    if layout.current_chapter >= len(layout.chapters):
        raise HTTPException(422, "所选章节超出范围")
    project = read_project(project_id, db)
    try:
        validate_chapters(project["source"], layout.chapters)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    if not project_db.replace_chapters(
        db, project_id, layout.layout_version, layout.current_chapter,
        [(chapter.title, chapter.start_line, chapter.end_line) for chapter in layout.chapters],
    ):
        raise HTTPException(409, "分章已更新或调整涉及已有草稿的章节，请保留这些章节的原文范围")
    return read_project(project_id, db)
