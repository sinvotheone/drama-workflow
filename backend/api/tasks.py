import json
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import FileResponse

from backend.api.dependencies import DatabaseConnection
from backend.api.images import GenerationInput, enqueue_images
from backend.services.image_requests import reference_path
from backend.api.videos import Generation, enqueue, resume
from backend.services.storage import data_dir

router = APIRouter(prefix="/api/tasks")
Kind = Literal["image", "video"]
Group = Literal["queued", "active", "completed", "failed", "paused", "cancelled"]
TABLES = {"image": "image_tasks", "video": "video_tasks"}

FEED = """
WITH jobs AS (
    SELECT 'image' kind, t.id, a.project_id, a.id target, a.name ||
           CASE WHEN coalesce(a.variant,'')='' THEN '' ELSE ' · ' || a.variant END label,
           t.channel_id, t.model, t.status, t.created_at, NULL remote_id, t.error
    FROM image_tasks t JOIN assets a ON a.id=t.asset_id
    UNION ALL
    SELECT 'video', id, project_id, position, printf('分镜 %03d', position+1),
           channel_id, model, status, created_at, remote_id, error FROM video_tasks
), filtered AS (
    SELECT *, CASE WHEN status IN ('generating','uploading','submitting','running','downloading')
                   THEN 'active' ELSE status END bucket
    FROM jobs WHERE (:kind IS NULL OR kind=:kind) AND (:project IS NULL OR project_id=:project)
      AND (:date_from IS NULL OR created_at >= :date_from)
      AND (:date_to IS NULL OR created_at <= :date_to)
)
"""


@router.get("/count")
def active_count(db: DatabaseConnection):
    return db.execute("""
        SELECT (SELECT COUNT(*) FROM image_tasks WHERE status IN ('queued','generating')) +
               (SELECT COUNT(*) FROM video_tasks WHERE status IN
                   ('queued','uploading','submitting','running','downloading'))
    """).fetchone()[0]


@router.get("")
def listing(db: DatabaseConnection, kind: Kind | None = None, project: int | None = None,
            status: Group | None = None, date_from: str | None = Query(None, min_length=19, max_length=32),
            date_to: str | None = Query(None, min_length=19, max_length=32),
            page: int = Query(1, ge=1), size: int = Query(30, ge=1, le=100)):
    args = dict(kind=kind, project=project, status=status, date_from=date_from, date_to=date_to,
                size=size, offset=(page-1)*size)
    with db:
        db.execute("BEGIN")
        counts = dict(db.execute(FEED + "SELECT bucket,count(*) FROM filtered GROUP BY bucket", args))
        rows = db.execute(FEED + """
            SELECT f.*, p.title project, c.name channel,
                CASE WHEN f.status IN ('failed','cancelled') AND f.channel_id IS NOT NULL THEN
                    CASE WHEN f.kind='image' THEN NOT EXISTS(
                        SELECT 1 FROM image_tasks WHERE asset_id=f.target AND id>f.id)
                    ELSE NOT EXISTS(SELECT 1 FROM video_tasks
                        WHERE project_id=f.project_id AND position=f.target AND id>f.id) END
                ELSE 0 END retryable
            FROM filtered f JOIN projects p ON p.id=f.project_id
            LEFT JOIN model_channels c ON c.id=f.channel_id
            WHERE :status IS NULL OR f.bucket=:status
            ORDER BY f.created_at DESC, f.id DESC, f.kind LIMIT :size OFFSET :offset
        """, args).fetchall()
    return dict(counts=counts, items=[dict(row) for row in rows])


def find(db, kind, task):
    if kind == "image":
        sql = "SELECT t.*,a.project_id FROM image_tasks t JOIN assets a ON a.id=t.asset_id WHERE t.id=?"
    else:
        sql = "SELECT * FROM video_tasks WHERE id=?"
    row = db.execute(sql, (task,)).fetchone()
    if not row:
        raise HTTPException(404, "任务不存在")
    return row


def output(db, kind, row):
    if row["status"] != "completed":
        raise HTTPException(404, "任务尚未完成")
    root = db.execute("SELECT storage_path FROM projects WHERE id=?", (row["project_id"],)).fetchone()[0]
    folder = data_dir(db) / root
    if kind == "image":
        try:
            return reference_path(folder, row["image_path"] or "", "images")
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "结果文件不存在或已移动") from exc
    path = (folder / (row[kind + "_path"] or "")).resolve()
    if path.parent != (folder / (kind + "s")).resolve() or not path.is_file():
        raise HTTPException(404, "结果文件不存在或已移动")
    return path


@router.get("/{kind}/{task}")
def detail(kind: Kind, task: int, db: DatabaseConnection):
    row = find(db, kind, task)
    path = None
    if row["status"] == "completed":
        try:
            path = str(output(db, kind, row))
        except HTTPException:
            pass
    return dict(snapshot=json.loads(row["snapshot"]), protocol=row["protocol_id"], path=path,
                status=row["status"], remote_id=row["remote_id"] if kind == "video" else None, error=row["error"])


@router.get("/{kind}/{task}/file")
def file(kind: Kind, task: int, db: DatabaseConnection):
    return FileResponse(output(db, kind, find(db, kind, task)))


@router.post("/{kind}/{task}/cancel")
def cancel(kind: Kind, task: int, db: DatabaseConnection):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = find(db, kind, task)
        if not db.execute(f"UPDATE {TABLES[kind]} SET status='cancelled' WHERE id=? AND status='queued'",
                          (task,)).rowcount:
            raise HTTPException(409, "只能取消尚未开始的排队任务")
        if kind == "image":
            db.execute("""UPDATE assets SET status=CASE WHEN image_path IS NULL THEN 'pending' ELSE 'completed' END,
                          generation_error=NULL, updated_at=CURRENT_TIMESTAMP WHERE id=? AND status='queued'""",
                       (row["asset_id"],))
    return {"ok": True}


@router.post("/{kind}/{task}/resume", status_code=202)
async def continue_task(kind: Kind, task: int, db: DatabaseConnection, request: Request):
    row = find(db, kind, task)
    if kind != "video" or row["status"] != "paused":
        raise HTTPException(409, "只能继续查询已暂停的视频任务")
    return await resume(row["project_id"], task, request, db)


@router.post("/{kind}/{task}/retry", status_code=202)
async def retry(kind: Kind, task: int, db: DatabaseConnection, request: Request, tasks: BackgroundTasks):
    row = find(db, kind, task)
    if row["status"] not in ("failed", "cancelled") or not row["channel_id"]:
        raise HTTPException(409, "该任务无法重新提交")
    snapshot = json.loads(row["snapshot"])
    if kind == "image":
        options = GenerationInput(**snapshot, asset_ids=[row["asset_id"]])
        return enqueue_images(row["project_id"], options, db, request, tasks, retry=row)
    ids = await enqueue(row["project_id"], [Generation(**snapshot)], None, request, db, retry=row)
    return {"id": ids[0]}
