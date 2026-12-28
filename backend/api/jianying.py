from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.api.dependencies import DatabaseConnection
from backend.services.jianying import DraftError, create_draft
from backend.services.storage import data_dir, jianying_drafts_dir, writable_directory
from backend.services.storyboard import sections

router = APIRouter(prefix="/api/projects/{project_id}/jianying")


def export_plan(project_id, db):
    project = db.execute("""
        SELECT title, storage_path, storyboard_content FROM projects
        JOIN project_documents ON project_id=id WHERE id=?
    """, (project_id,)).fetchone()
    if not project:
        raise HTTPException(404, "项目不存在")

    videos = {row["position"]: row for row in db.execute("""
        SELECT position, id, video_path FROM video_tasks
        WHERE project_id=? AND selected=1 AND status='completed'
    """, (project_id,))}
    folder = data_dir(db) / project["storage_path"] if project["storage_path"] else None
    root = (folder / "videos").resolve() if folder else None
    ready, missing, paths = [], [], []
    for position, heading, _ in sections(project["storyboard_content"]):
        row = videos.get(position)
        path = (folder / row["video_path"]).resolve() if folder and row and row["video_path"] else None
        entry = {"position": position, "title": heading.group(0)[2:].strip()}
        if path and path.parent == root and path.is_file():
            ready.append({**entry, "task_id": row["id"]})
            paths.append(path)
        else:
            missing.append({**entry, "reason": "视频文件丢失" if row else "暂无选用视频"})
    return project["title"], ready, missing, paths


@router.get("")
def preview(project_id: int, db: DatabaseConnection):
    _, ready, missing, _ = export_plan(project_id, db)
    return {"directory": jianying_drafts_dir(db), "ready": ready, "missing": missing}


class ExportInput(BaseModel):
    task_ids: list[int]
    directory: str
    allow_partial: bool = False


@router.post("", status_code=201)
def export(project_id: int, selection: ExportInput, db: DatabaseConnection):
    directory = jianying_drafts_dir(db)
    if not directory:
        raise HTTPException(422, "请先在「设置 → 数据存储」配置剪映草稿目录")
    title, ready, missing, paths = export_plan(project_id, db)
    if selection.directory != directory or selection.task_ids != [item["task_id"] for item in ready]:
        raise HTTPException(409, "选用版本、文件或草稿目录已变化，请重新检查")
    if not paths or (missing and not selection.allow_partial):
        raise HTTPException(409, "请补齐缺失分镜，或确认仅导出已有视频")
    try:
        root = writable_directory(directory)
    except (ValueError, OSError) as exc:
        raise HTTPException(422, "剪映草稿目录不存在或不可写，请检查存储设置") from exc
    try:
        path = create_draft(root, title, paths)
    except DraftError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"name": path.name, "path": str(path), "count": len(paths)}
