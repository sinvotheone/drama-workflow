import io
from uuid import uuid4

import av
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from backend.api.dependencies import DatabaseConnection
from backend.services.storage import data_dir

router = APIRouter(prefix="/api/projects/{project_id}/assets/{asset_id}/audio")
LIMIT = 20 * 1024 * 1024
FORMATS = {"wav": ("wav", "audio/wav"), "mp3": ("mp3", "audio/mpeg"),
           "m4a": ("mov", "audio/mp4"), "aac": ("aac", "audio/aac")}


def character(db, project_id, asset_id):
    row = db.execute("""
        SELECT storage_path, audio_path FROM assets JOIN projects ON projects.id=assets.project_id
        WHERE project_id=? AND assets.id=? AND asset_type='character'
    """, (project_id, asset_id)).fetchone()
    if not row:
        raise HTTPException(404, "角色资产不存在")
    return data_dir(db) / row["storage_path"], row["audio_path"]


def duration(content, ext):
    try:
        with av.open(io.BytesIO(content), format=FORMATS[ext][0], options={"protocol_whitelist": "pipe"}) as media:
            if len(media.streams.audio) != 1 or any(not (v.disposition & av.stream.Disposition.attached_pic) for v in media.streams.video):
                raise ValueError
            track = media.streams.audio[0]
            samples = sum(frame.samples for frame in media.decode(audio=0))
            if samples and track.rate:
                return samples / track.rate
    except (av.FFmpegError, ValueError, OSError, EOFError):
        pass
    raise HTTPException(422, "无法读取音频，请检查格式或文件是否损坏")


def change(db, project_id, asset_id, content=None, ext=None):
    folder, _ = character(db, project_id, asset_id)
    directory = folder / "audio"
    if directory.resolve().parent != folder.resolve() or directory.is_symlink():
        raise HTTPException(409, "音频目录异常")
    target = relative = seconds = None
    if content is not None:
        seconds = duration(content, ext)
        relative = f"audio/{asset_id}-{uuid4().hex}.{ext}"
        directory.mkdir(exist_ok=True)
        target = folder / relative
    try:
        if target:
            target.write_bytes(content)
        with db:
            db.execute("BEGIN IMMEDIATE")
            _, old = character(db, project_id, asset_id)
            if old and db.execute("""
                SELECT 1 FROM video_tasks WHERE project_id=? AND status IN ('queued','uploading')
                AND instr(snapshot, ?) > 0 LIMIT 1
            """, (project_id, old)).fetchone():
                raise HTTPException(409, "视频任务正在使用该音色，请在上传完成后再修改")
            db.execute("""UPDATE assets SET audio_path=?, audio_seconds=?, updated_at=CURRENT_TIMESTAMP
                          WHERE project_id=? AND id=?""", (relative, seconds, project_id, asset_id))
    except Exception:
        if target:
            target.unlink(missing_ok=True)
        raise
    if old and (folder / old).parent == directory:
        try:
            (folder / old).unlink(missing_ok=True)
        except OSError:
            pass  # Windows may still have the previous preview open.
    return {"audio_path": relative, "audio_seconds": seconds}


@router.put("")
async def upload(project_id: int, asset_id: int, ext: str, request: Request, db: DatabaseConnection):
    ext = ext.lower()
    if ext not in FORMATS:
        raise HTTPException(422, "仅支持 MP3、WAV、M4A 和 AAC")
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > LIMIT:
            raise HTTPException(413, "音频不能超过 20 MB")
        content.extend(chunk)
    if not content:
        raise HTTPException(422, "音频为空")
    return await run_in_threadpool(change, db, project_id, asset_id, content, ext)


@router.delete("")
def remove(project_id: int, asset_id: int, db: DatabaseConnection):
    return change(db, project_id, asset_id)


@router.get("")
def preview(project_id: int, asset_id: int, db: DatabaseConnection):
    folder, relative = character(db, project_id, asset_id)
    path = (folder / (relative or "")).resolve()
    if not relative or path.parent != (folder / "audio").resolve() or not path.is_file():
        raise HTTPException(404, "未找到角色音频")
    return FileResponse(path, media_type=FORMATS[path.suffix[1:]][1], headers={"Cache-Control": "no-store"})
