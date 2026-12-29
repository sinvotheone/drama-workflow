import asyncio
import sqlite3
from io import BytesIO

import av

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.api.dependencies import DatabaseConnection
from backend.api.storyboard import storyboard
from backend.api.video_styles import active_style
from backend.db.model_channels import get_connection_settings
from backend.plugins import Reference, VideoRequest
from backend.protocols.base import Connection
from backend.services.image_requests import reference_path
from backend.services.storage import data_dir
from backend.services.video_tasks import schedule

router = APIRouter(prefix="/api/projects/{project_id}/videos")


class SelectedImage(BaseModel):
    id: int
    image_path: str


class SelectedAudio(BaseModel):
    id: int
    audio_path: str


class Generation(BaseModel):
    position: int = Field(ge=0)
    channel_id: int
    model: str
    duration: int = Field(gt=0)
    aspect_ratio: str = Field(pattern=r"\S")
    resolution: str = Field(pattern=r"\S")
    prompt: str = Field(min_length=1)
    image_mapping: str = ""
    audios: list[SelectedAudio] = Field(default_factory=list, max_length=128)
    images: list[SelectedImage] = Field(min_length=1, max_length=128)


def project_folder(db, project_id):
    row = db.execute("SELECT storage_path FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "项目不存在")
    folder = data_dir(db) / row[0]
    if not (folder / "videos").is_dir():
        raise HTTPException(409, "视频目录不存在，请检查项目目录")
    return folder


def channel_plugin(request, db, channel_id):
    channel = get_connection_settings(db, channel_id)
    if not channel or channel["kind"] != "video" or not channel["protocol_id"]:
        raise HTTPException(422, "请选择已配置插件的视频渠道")
    try:
        plugin = request.app.state.video_plugins.create(
            channel["protocol_id"], Connection(channel["base_url"], channel["api_key"]))
    except (Exception, SystemExit):
        raise HTTPException(422, "无法加载视频插件，请检查插件是否启用") from None
    return channel, plugin


@router.get("")
def list_tasks(project_id: int, position: int, db: DatabaseConnection):
    return [dict(r) for r in db.execute("""
        SELECT id, status, remote_id, error, created_at, model, selected FROM video_tasks
        WHERE project_id = ? AND position = ? ORDER BY id DESC
    """, (project_id, position))]


class Batch(BaseModel):
    concurrency: int | None = Field(default=None, ge=1, le=128, strict=True)
    items: list[Generation] = Field(min_length=1, max_length=1000)


@router.get("/progress")
def progress(project_id: int, db: DatabaseConnection):
    return [dict(row) for row in db.execute("""
        WITH summary AS (
            SELECT position, COUNT(CASE WHEN status='completed' THEN 1 END) versions,
                   MAX(CASE WHEN selected=1 THEN id END) selected_id,
                   COALESCE(MAX(CASE WHEN status IN ('queued','uploading','submitting','running','downloading')
                                     THEN id END), MAX(id)) current_id
            FROM video_tasks WHERE project_id=? GROUP BY position
        )
        SELECT s.position, s.versions, s.selected_id, t.id, t.status
        FROM summary s JOIN video_tasks t ON t.id=s.current_id ORDER BY s.position
    """, (project_id,))]


def prepare(data, block, assets, folder, batch, style):
    bound = {i for ref in block["refs"] for i in ref["ids"]}
    image_ids = {image.id for image in data.images}
    voice_ids = {audio.id for audio in data.audios}
    if len(voice_ids) != len(data.audios):
        raise HTTPException(422, "同一角色的音频不可重复提交")
    voice_only = {i for i in voice_ids if i in assets and not assets[i]["image_path"]}
    if batch and bound != image_ids | voice_only:
        raise HTTPException(409, f"{block['title']} 参考图不完整或绑定已变更，请核对")
    refs = []
    for image in data.images:
        if image.id not in bound or image.id not in assets or assets[image.id]["image_path"] != image.image_path:
            raise HTTPException(409, f"{block['title']} 参考图已变化，请刷新分镜后重新确认")
        try:
            path = reference_path(folder, image.image_path, "images")
        except (OSError, ValueError) as exc:
            raise HTTPException(422, f"{block['title']} 参考图文件不存在") from exc
        refs.append(Reference(kind="image", path=path))
    lines = []
    for number, audio in enumerate(data.audios, 1):
        asset = assets.get(audio.id)
        if (not asset or audio.id not in bound or asset["type"] != "character"
                or not audio.audio_path or asset["audio_path"] != audio.audio_path):
            raise HTTPException(409, f"{block['title']} 角色音色已变化，请刷新分镜后重新确认")
        path = (folder / audio.audio_path).resolve()
        if path.parent != (folder / "audio").resolve() or not path.is_file():
            raise HTTPException(422, f"{block['title']} 角色音频不存在")
        refs.append(Reference(kind="audio", path=path, seconds=asset["audio_seconds"]))
        lines.append(f"@音频{number} 对应{asset['name']}的声音")
    if not data.prompt.strip():
        raise HTTPException(422, f"{block['title']} 提示词为空")
    mapping = "\n".join(filter(None, [data.image_mapping.strip(), *lines]))
    prompt = "\n\n".join(filter(None, [style["prompt"] if style else "", mapping, data.prompt.strip()]))
    return VideoRequest(model=data.model, mode="reference", prompt=prompt, references=refs,
                        duration=data.duration, aspect_ratio=data.aspect_ratio, resolution=data.resolution)


async def enqueue(project_id, items, concurrency, request, db, retry=None):
    data = items[0]
    if len({item.position for item in items}) != len(items):
        raise HTTPException(422, "不能重复选择同一分镜")
    if any((item.channel_id, item.model) != (data.channel_id, data.model) for item in items):
        raise HTTPException(422, "同一批次请选择相同渠道和模型")
    folder = project_folder(db, project_id)
    channel, plugin = channel_plugin(request, db, data.channel_id)
    if not db.execute("SELECT 1 FROM model_channel_models WHERE channel_id=? AND model=?",
                      (data.channel_id, data.model)).fetchone():
        raise HTTPException(422, "模型未在渠道中启用")
    board = await asyncio.to_thread(storyboard, project_id, db)
    issues = []
    for item in items:
        if item.position >= len(board["blocks"]):
            raise HTTPException(404, "分镜不存在")
        block = board["blocks"][item.position]
        missing = [r["label"] for r in block["refs"] if not r["ids"] and not r["manual"]]
        if missing:
            issues.append(block["title"] + "：" + "、".join(missing))
    if issues:
        raise HTTPException(422, "请先核对参考素材：" + "；".join(issues))
    assets = {a["id"]: a for a in board["assets"]}
    if retry and (channel["base_url"] != retry["base_url"] or channel["protocol_id"] != retry["protocol_id"]):
        raise HTTPException(409, "原渠道地址或协议已变更")
    style = None if retry else active_style(db)
    prepared = [prepare(item, board["blocks"][item.position], assets, folder, concurrency is not None, style)
                for item in items]
    if retry:
        # The stored prompt already includes style and reference mappings.
        prepared[0] = prepared[0].model_copy(update={"prompt": data.prompt})
    try:
        models = await asyncio.to_thread(plugin.get_models)
    except (Exception, SystemExit):
        raise HTTPException(502, "无法读取渠道模型目录，请稍后重试") from None
    model = next((m for m in models if m.id == data.model), None)
    if not model:
        raise HTTPException(422, "模型不可用")
    for item, params in zip(items, prepared):
        try:
            params.validate_for(model)
            await asyncio.to_thread(plugin.validate_request, params, model)
        except ValueError as exc:
            raise HTTPException(422, f"{board['blocks'][item.position]['title']} {exc}") from exc
        except (Exception, SystemExit):
            raise HTTPException(422, f"{board['blocks'][item.position]['title']} 插件校验失败") from None
    jobs = []
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
                raise HTTPException(404, "项目不存在")
            if retry:
                latest = db.execute("SELECT MAX(id) FROM video_tasks WHERE project_id=? AND position=?",
                                    (project_id, data.position)).fetchone()[0]
                if latest != retry["id"]:
                    raise HTTPException(409, "该分镜已有更新的任务")
            # The catalog request may take time. Pin the validated files before enqueuing.
            for item, params in zip(items, prepared):
                for voice in item.audios:
                    if not db.execute("SELECT 1 FROM assets WHERE project_id=? AND id=? AND audio_path=?",
                                      (project_id, voice.id, voice.audio_path)).fetchone():
                        raise HTTPException(409, "角色音色已变化，请刷新分镜后重新确认")
                task = db.execute("""
                    INSERT INTO video_tasks(project_id, position, channel_id, protocol_id, base_url, model, snapshot, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'queued')
                """, (project_id, item.position, item.channel_id, channel["protocol_id"], channel["base_url"],
                      item.model, item.model_copy(update={"prompt": params.prompt}).model_dump_json())).lastrowid
                jobs.append((folder, task, item.position, plugin, params, None))
    except sqlite3.IntegrityError:
        raise HTTPException(409, f"{board['blocks'][item.position]['title']} 已有任务在执行，本次未提交") from None
    await schedule(request.app, data.channel_id, jobs, concurrency or request.app.state.stages.settings.video_concurrency)
    return [job[1] for job in jobs]


@router.post("/batch", status_code=202)
async def batch_generate(project_id: int, data: Batch, request: Request, db: DatabaseConnection):
    ids = await enqueue(project_id, data.items, data.concurrency or request.app.state.stages.settings.video_concurrency, request, db)
    return {"ids": ids}


@router.post("", status_code=202)
async def generate(project_id: int, data: Generation, request: Request, db: DatabaseConnection):
    ids = await enqueue(project_id, [data], None, request, db)
    return {"id": ids[0]}


@router.post("/{task}/resume", status_code=202)
async def resume(project_id: int, task: int, request: Request, db: DatabaseConnection):
    folder = project_folder(db, project_id)
    row = db.execute("SELECT * FROM video_tasks WHERE project_id=? AND id=?", (project_id, task)).fetchone()
    if not row or not row["remote_id"]:
        raise HTTPException(404, "缺少远端任务号")
    channel, plugin = channel_plugin(request, db, row["channel_id"])
    if channel["base_url"] != row["base_url"] or channel["protocol_id"] != row["protocol_id"]:
        raise HTTPException(409, "原渠道地址或协议已变更")
    try:
        with db:
            if not db.execute("""
                UPDATE video_tasks SET status='running', error=NULL WHERE id=? AND status='paused'
            """, (task,)).rowcount:
                raise HTTPException(409, "任务当前无法恢复")
    except sqlite3.IntegrityError:
        raise HTTPException(409, "该分镜已有任务在执行") from None
    await schedule(request.app, row["channel_id"], [(folder, task, row["position"], plugin, None, row["remote_id"])],
                   request.app.state.stages.settings.video_concurrency)
    return {"id": task}


def video_path(project_id, task, db):
    folder = project_folder(db, project_id)
    row = db.execute("""
        SELECT video_path FROM video_tasks WHERE project_id=? AND id=? AND status='completed'
    """, (project_id, task)).fetchone()
    if row and row[0]:
        path = (folder / row[0]).resolve()
        if path.parent == (folder / "videos").resolve() and path.is_file():
            return path
    raise HTTPException(404, "未找到视频文件")


@router.get("/{task}/file")
def video_file(project_id: int, task: int, db: DatabaseConnection):
    return FileResponse(video_path(project_id, task, db), media_type="video/mp4")


@router.put("/{task}/select")
def select_video(project_id: int, task: int, db: DatabaseConnection):
    with db:
        db.execute("BEGIN IMMEDIATE")
        video_path(project_id, task, db)
        db.execute("""UPDATE video_tasks SET selected=0 WHERE project_id=? AND selected=1
                      AND position=(SELECT position FROM video_tasks WHERE id=?)""", (project_id, task))
        db.execute("UPDATE video_tasks SET selected=1 WHERE id=?", (task,))
    return {"id": task}


@router.get("/{task}/thumbnail")
def thumbnail(project_id: int, task: int, db: DatabaseConnection):
    path = video_path(project_id, task, db)
    try:
        with av.open(str(path), format="mov", options={"protocol_whitelist": "file"}) as container:
            frame = next(container.decode(video=0))
            image = frame.to_image()
            image.thumbnail((192, 108))
            buf = BytesIO()
            image.save(buf, "JPEG", quality=80)
    except (av.FFmpegError, OSError, StopIteration, ValueError, IndexError):
        raise HTTPException(404, "无法读取视频缩略图") from None
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
