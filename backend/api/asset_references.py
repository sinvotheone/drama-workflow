from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from backend.api.dependencies import DatabaseConnection
from backend.services.image_requests import MAX_REFERENCE_BYTES, reference_path, validate_reference
from backend.services.storage import data_dir

router = APIRouter(prefix="/api/projects/{project_id}/assets")


def asset_folder(db, project_id, asset_id):
    row = db.execute("""
        SELECT p.storage_path FROM assets a JOIN projects p ON p.id=a.project_id
        WHERE a.project_id=? AND a.id=?
    """, (project_id, asset_id)).fetchone()
    if row is None:
        raise HTTPException(404, "资产不存在")
    return data_dir(db) / row["storage_path"]


def source_owned(db, project_id, asset_id, relative):
    return db.execute("""
        SELECT 1 FROM assets a WHERE a.project_id=? AND a.id=? AND (
            a.image_path=? OR EXISTS (
                SELECT 1 FROM asset_images i WHERE i.asset_id=a.id AND i.image_path=?
            )
        )
    """, (project_id, asset_id, relative, relative)).fetchone() is not None


@router.get("/references")
def list_references(project_id: int, db: DatabaseConnection):
    return [dict(row) for row in db.execute("""
        SELECT r.id, r.asset_id, r.name, r.mime FROM asset_references r
        JOIN assets a ON a.id=r.asset_id WHERE a.project_id=? AND r.removed=0 ORDER BY r.id
    """, (project_id,))]


def save_reference(db, project_id, asset_id, name, content):
    try:
        mime = validate_reference(content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    suffix = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[mime]
    name = Path(name.replace(chr(92), "/")).name[:255] or f"参考图.{suffix}"
    relative = f"references/{uuid4().hex}.{suffix}"
    target = None
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            folder = asset_folder(db, project_id, asset_id)
            directory = folder / "references"
            if directory.is_symlink() or directory.resolve().parent != folder.resolve():
                raise HTTPException(409, "项目参考图目录异常")
            directory.mkdir(exist_ok=True)
            destination = folder / relative
            with destination.open("xb") as stream:
                target = destination
                stream.write(content)
            ref_id = db.execute("""
                INSERT INTO asset_references(asset_id,path,name,mime) VALUES(?,?,?,?)
            """, (asset_id, relative, name, mime)).lastrowid
    except Exception:
        if target:
            target.unlink(missing_ok=True)
        raise
    return {"id": ref_id, "asset_id": asset_id, "name": name, "mime": mime}


@router.post("/{asset_id}/references", status_code=201)
async def upload_reference(project_id: int, asset_id: int, request: Request, db: DatabaseConnection,
                           name: str = Query(min_length=1, max_length=255)):
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_REFERENCE_BYTES:
            raise HTTPException(413, "单张参考图不能超过 16 MB")
        content.extend(chunk)
    return await run_in_threadpool(save_reference, db, project_id, asset_id, name, content)


class ReferenceSource(BaseModel):
    asset_id: int = Field(gt=0)
    image_path: str = Field(min_length=1, max_length=512)


@router.post("/{asset_id}/references/copy", status_code=201)
def copy_reference(project_id: int, asset_id: int, source: ReferenceSource, db: DatabaseConnection):
    folder = asset_folder(db, project_id, asset_id)
    if not source_owned(db, project_id, source.asset_id, source.image_path):
        raise HTTPException(422, "源图片不属于当前项目或版本不存在")
    try:
        path = reference_path(folder, source.image_path, "images")
        with path.open("rb") as stream:
            content = stream.read(MAX_REFERENCE_BYTES + 1)
    except (ValueError, OSError) as exc:
        raise HTTPException(422, "无法读取源图片") from exc
    if len(content) > MAX_REFERENCE_BYTES:
        raise HTTPException(413, "单张参考图不能超过 16 MB")
    return save_reference(db, project_id, asset_id, path.name, content)


@router.get("/{asset_id}/references/{reference_id}")
def preview_reference(project_id: int, asset_id: int, reference_id: int, db: DatabaseConnection):
    folder = asset_folder(db, project_id, asset_id)
    row = db.execute("SELECT path,mime FROM asset_references WHERE id=? AND asset_id=? AND removed=0",
                     (reference_id, asset_id)).fetchone()
    if row:
        try:
            path = reference_path(folder, row["path"], "references")
        except (ValueError, OSError):
            pass
        else:
            return FileResponse(path, media_type=row["mime"], headers={"Cache-Control": "no-store"})
    raise HTTPException(404, "参考图不存在")


@router.delete("/{asset_id}/references/{reference_id}", status_code=204)
def remove_reference(project_id: int, asset_id: int, reference_id: int, db: DatabaseConnection):
    with db:
        asset_folder(db, project_id, asset_id)
        if not db.execute("UPDATE asset_references SET removed=1 WHERE id=? AND asset_id=? AND removed=0",
                          (reference_id, asset_id)).rowcount:
            raise HTTPException(404, "参考图不存在")
