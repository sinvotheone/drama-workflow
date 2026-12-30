import json
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.api.asset_references import source_owned
from backend.api.dependencies import DatabaseConnection
from backend.protocols.base import ImageParams
from backend.protocols.gpt_image_json import SIZES
from backend.services.image_requests import (
    MAX_BYTES, MAX_CONCURRENCY, MAX_REFERENCE_BYTES, ChannelQueue, generate_batch, image_channel,
    image_stem, save_image, validate_reference, reference_path,
)
from backend.services.storage import data_dir

router = APIRouter(prefix="/api/projects/{project_id}/assets")


class ImageReference(BaseModel):
    id: int = Field(gt=0)
    image_path: str = Field(min_length=1, max_length=512)


class GenerationInput(BaseModel):
    asset_ids: list[int] = Field(min_length=1, max_length=1000)
    channel_id: int
    concurrency: int | None = Field(default=None, ge=1, le=MAX_CONCURRENCY, strict=True)
    model: str
    n: int = Field(default=1, ge=1, le=10, strict=True)
    aspect_ratio: str = "16:9"
    resolution: Literal["1K", "2K", "4K"] = "2K"
    references: list[ImageReference] = Field(default_factory=list, max_length=4)
    asset_references: dict[int, Annotated[list[Annotated[int, Field(gt=0)]], Field(max_length=128)]] = Field(
        default_factory=dict, max_length=1000
    )


@router.post("/generate", status_code=202)
def generate(project_id: int, options: GenerationInput, db: DatabaseConnection,
             request: Request, tasks: BackgroundTasks):
    return enqueue_images(project_id, options, db, request, tasks)


def enqueue_images(project_id, options, db, request, tasks, retry=None):
    # 批量要生图的ids
    ids = list(dict.fromkeys(options.asset_ids))
    if options.asset_references.keys() - set(ids):
        raise HTTPException(422, "只能为本次生成的资产选择参考图")
    if options.references and (not retry or options.asset_references):
        raise HTTPException(422, "请为每项资产单独选择参考图")
    if options.aspect_ratio not in SIZES:
        raise HTTPException(422, "不支持该图片比例")
    with db:
        db.execute("BEGIN IMMEDIATE")
        try:
            protocol, connection = image_channel(db, options.channel_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if not db.execute("SELECT 1 FROM model_channel_models WHERE channel_id = ? AND model = ?",
                          (options.channel_id, options.model)).fetchone():
            raise HTTPException(422, "请选择该图片渠道已配置的模型")
        placeholders = ",".join("?" for _ in ids)
        rows = db.execute(f"""
            SELECT a.id, a.prompt, a.status, p.storage_path FROM assets a JOIN projects p ON p.id = a.project_id
            WHERE a.project_id = ? AND a.id IN ({placeholders}) ORDER BY a.position
        """, (project_id, *ids)).fetchall()
        if len(rows) != len(ids):
            raise HTTPException(404, "所选资产不存在或不属于当前项目")
        if any(row["status"] in ("queued", "generating") for row in rows):
            raise HTTPException(409, "所选资产已在队列中，请勿重复提交")
        folder = data_dir(db) / rows[0]["storage_path"]
        if not (folder / "images").is_dir():
            raise HTTPException(409, "项目图片目录不存在，请检查项目路径")
        if retry:
            latest = db.execute("SELECT id FROM image_tasks WHERE asset_id=? ORDER BY id DESC LIMIT 1",
                                (retry["asset_id"],)).fetchone()
            if latest[0] != retry["id"]:
                raise HTTPException(409, "该资产已有更新的任务")
            if retry["base_url"] != connection.base_url or retry["protocol_id"] != protocol.id:
                raise HTTPException(409, "原渠道地址或协议已变更")
        cap = db.execute("SELECT max_reference_images FROM model_channels WHERE id=?",
                         (options.channel_id,)).fetchone()[0]
        legacy_paths = []
        for ref in options.references:
            if not source_owned(db, project_id, ref.id, ref.image_path):
                raise HTTPException(422, "参考图片不属于当前项目或版本不存在")
            legacy_paths.append(ref.image_path)
        jobs = []
        for row in rows:
            selected = list(dict.fromkeys(options.asset_references.get(row["id"], [])))
            if len(selected) + len(legacy_paths) > cap:
                raise HTTPException(422, f"资产 {row['id']} 的参考图超过当前渠道上限（{cap} 张）")
            paths = list(legacy_paths)
            if selected:
                placeholders = ",".join("?" for _ in selected)
                references = db.execute(f"""
                    SELECT id, path FROM asset_references
                    WHERE asset_id=? AND (removed=0 OR ?) AND id IN ({placeholders})
                """, (row["id"], bool(retry), *selected))
                by_id = {ref["id"]: ref["path"] for ref in references}
                if len(by_id) != len(selected):
                    raise HTTPException(422, "参考图不属于该资产或已移除")
                paths.extend(by_id[ref_id] for ref_id in selected)
            try:
                directory = "images" if legacy_paths else "references"
                total = sum(reference_path(folder, path, directory).stat().st_size for path in paths)
            except (OSError, ValueError) as exc:
                raise HTTPException(422, "参考图片文件不存在或不可读取") from exc
            if total > MAX_REFERENCE_BYTES:
                raise HTTPException(422, "单次请求的参考图片总大小不能超过 16 MB")
            prompt = json.loads(retry["snapshot"])["prompt"] if retry else row["prompt"]
            params = ImageParams(options.model, prompt, options.aspect_ratio, options.resolution, n=options.n)
            snapshot = options.model_dump(exclude={"asset_ids", "concurrency", "asset_references"}) | {
                "prompt": prompt, "asset_references": {row["id"]: selected} if selected else {},
            }
            task_id = db.execute("""
                INSERT INTO image_tasks(asset_id,channel_id,protocol_id,base_url,model,snapshot,status)
                VALUES(?,?,?,?,?,?,'queued')
            """, (row["id"], options.channel_id, protocol.id, connection.base_url, options.model,
                  json.dumps(snapshot, ensure_ascii=False))).lastrowid
            jobs.append((task_id, row["id"], params, tuple(paths)))
        db.executemany("""
            UPDATE assets SET status = 'queued', generation_error = NULL, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, [(i,) for i in ids])
    queue = request.app.state.image_queues.setdefault(options.channel_id, ChannelQueue())
    tasks.add_task(generate_batch, request.app.state.database, folder, protocol, connection, jobs,
                   queue, options.concurrency or request.app.state.stages.settings.image_concurrency,
                   request.app.state.stages.settings.request_timeout)
    return {"queued": len(jobs)}


@router.get("/progress")
def progress(project_id: int, db: DatabaseConnection):
    return [dict(row) for row in db.execute("""
        SELECT id, status, image_path, generation_error FROM assets WHERE project_id = ?
    """, (project_id,))]


@router.get("/{asset_id}/image")
def asset_image(project_id: int, asset_id: int, db: DatabaseConnection):
    row = db.execute("""
        SELECT storage_path, image_path FROM assets a JOIN projects p ON p.id = a.project_id
        WHERE a.project_id = ? AND a.id = ?
    """, (project_id, asset_id)).fetchone()
    if row and row["image_path"]:
        folder = data_dir(db) / row["storage_path"]
        try:
            path = reference_path(folder, row["image_path"], "images")
        except (OSError, ValueError):
            pass
        else:
            return FileResponse(path, headers={"Cache-Control": "no-cache"})
    raise HTTPException(404, "未找到资产图片")


def store_uploaded_image(db, project_id: int, asset_id: int, content: bytes):
    try:
        validate_reference(content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""
            SELECT a.name, a.variant, a.asset_code, a.asset_type, a.status, p.storage_path
            FROM assets a JOIN projects p ON p.id=a.project_id
            WHERE a.project_id=? AND a.id=?
        """, (project_id, asset_id)).fetchone()
        if not row:
            raise HTTPException(404, "资产不存在")
        if row["status"] in ("queued", "generating"):
            raise HTTPException(409, "请等当前生成任务结束后再上传")
        folder = data_dir(db) / row["storage_path"]
        version = db.execute("SELECT count(*) + 1 FROM asset_images WHERE asset_id=?", (asset_id,)).fetchone()[0]
        try:
            path = save_image(folder, row["asset_type"], image_stem(row["name"], row["variant"], row["asset_code"]),
                             version, content)
        except (KeyError, OSError, ValueError) as exc:
            raise HTTPException(422, "图片格式不支持或保存失败") from exc
        db.execute("INSERT INTO asset_images (asset_id,image_path,prompt) VALUES (?,?,?)",
                   (asset_id, path, "手动上传"))
        db.execute("""
            UPDATE assets SET image_path=?, status='completed', generation_error=NULL,
                              updated_at=CURRENT_TIMESTAMP WHERE id=?
        """, (path, asset_id))
    return {"image_path": path}


@router.post("/{asset_id}/upload", status_code=201)
async def upload_image(project_id: int, asset_id: int, request: Request, db: DatabaseConnection):
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "图片不能超过 32 MB")
        content.extend(chunk)
    if not content:
        raise HTTPException(422, "图片不能为空")
    return await run_in_threadpool(store_uploaded_image, db, project_id, asset_id, bytes(content))


@router.get("/{asset_id}/folder")
def asset_folder(project_id: int, asset_id: int, db: DatabaseConnection):
    row = db.execute("""
        SELECT p.storage_path, a.image_path FROM assets a JOIN projects p ON p.id=a.project_id
        WHERE a.project_id=? AND a.id=?
    """, (project_id, asset_id)).fetchone()
    if not row:
        raise HTTPException(404, "资产不存在")
    folder = data_dir(db) / row["storage_path"]
    try:
        target = reference_path(folder, row["image_path"], "images") if row["image_path"] else None
    except (OSError, ValueError) as exc:
        raise HTTPException(404, "图片文件不存在") from exc
    if target is None:
        raise HTTPException(404, "图片目录不存在")
    return {"path": str(target.parent.resolve())}


@router.delete("/{asset_id}/images/{image_id}", status_code=204)
def delete_image(project_id: int, asset_id: int, image_id: int, db: DatabaseConnection):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""
            SELECT i.image_path, a.image_path AS current_path, a.status, p.storage_path
            FROM asset_images i JOIN assets a ON i.asset_id=a.id JOIN projects p ON a.project_id=p.id
            WHERE p.id=? AND a.id=? AND i.id=?
        """, (project_id, asset_id, image_id)).fetchone()
        if not row:
            raise HTTPException(404, "图片版本不存在")
        if row["status"] in ("queued", "generating"):
            raise HTTPException(409, "请等生图结束后再删除图片")
        try:
            path = reference_path(data_dir(db) / row["storage_path"], row["image_path"], "images")
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "图片文件不存在") from exc
        db.execute("DELETE FROM asset_images WHERE id=?", (image_id,))
        if row["current_path"] == row["image_path"]:
            next_row = db.execute(
                "SELECT image_path FROM asset_images WHERE asset_id=? ORDER BY id DESC LIMIT 1",
                (asset_id,),
            ).fetchone()
            next_path = next_row["image_path"] if next_row else None
            db.execute("""
                UPDATE assets SET image_path=?, status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?
            """, (next_path, "completed" if next_path else "pending", asset_id))
        try:
            path.unlink()
        except FileNotFoundError:
            pass


@router.get("/{asset_id}/images")
def image_history(project_id: int, asset_id: int, db: DatabaseConnection):
    return [dict(row) for row in db.execute("""
        SELECT i.id, i.image_path FROM asset_images i JOIN assets a ON a.id = i.asset_id
        WHERE a.project_id = ? AND a.id = ? ORDER BY i.id
    """, (project_id, asset_id))]


@router.put("/{asset_id}/images/{image_id}")
def select_image(project_id: int, asset_id: int, image_id: int, db: DatabaseConnection):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""
            SELECT i.image_path, a.status, p.storage_path FROM asset_images i
            JOIN assets a ON i.asset_id = a.id JOIN projects p ON a.project_id = p.id
            WHERE p.id = ? AND a.id = ? AND i.id = ?
        """, (project_id, asset_id, image_id)).fetchone()
        if not row:
            raise HTTPException(404, "图片版本不存在")
        if row["status"] in ("queued", "generating"):
            raise HTTPException(409, "请等生图结束后再切换图片")
        try:
            reference_path(data_dir(db) / row["storage_path"], row["image_path"], "images")
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "图片文件不存在") from exc
        db.execute("UPDATE assets SET image_path = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                   (row["image_path"], asset_id))
    return {"image_path": row["image_path"]}
