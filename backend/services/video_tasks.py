import asyncio
import time
from pathlib import Path

import httpx

from backend.db.database import connect
from backend.plugins import VideoPlugin, VideoRequest


def update(database, task, status, *, remote_id=None, error=None, path=None):
    with connect(database) as db, db:
        db.execute("""
            UPDATE video_tasks SET status = ?, remote_id = COALESCE(?, remote_id),
                error = ?, video_path = ? WHERE id = ?
        """, (status, remote_id, error, path, task))


async def run_video(database: Path, folder: Path, task: int, position: int, plugin: VideoPlugin,
                    request: VideoRequest | None, remote_id: str | None, pool, interval=20):
    def call(operation, *args):
        return asyncio.get_running_loop().run_in_executor(pool, operation, *args)

    phase = "上传参考图"
    temporary = folder / "videos" / f".{task}.part"
    try:
        if request is not None:
            update(database, task, "uploading")
            media = await call(plugin.prepare_references, request)
            phase = "提交"
            update(database, task, "submitting")
            remote_id = await call(plugin.submit, request, media)
            if not remote_id:
                raise ValueError("缺少任务号")
            update(database, task, "running", remote_id=remote_id)
        phase = "查询"
        deadline = time.monotonic() + 3600
        while time.monotonic() < deadline:
            try:
                result = await call(plugin.query, remote_id)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code < 500 and exc.response.status_code != 429:
                    raise
            except httpx.TransportError:
                pass
            else:
                if result.status == "failed":
                    update(database, task, "failed", error=result.error)
                    return
                if result.status == "completed":
                    phase = "下载"
                    update(database, task, "downloading")
                    filename = f"videos/分镜{position + 1:03d}_{task}.mp4"
                    await call(plugin.download, result, temporary)
                    temporary.replace(folder / filename)
                    update(database, task, "completed", path=filename)
                    return
            await asyncio.sleep(interval)
        update(database, task, "paused", error="轮询已满一小时，可继续查询")
    except (Exception, SystemExit) as exc:
        detail = f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
        message = f"{phase}失败（{detail}）"
        if phase == "提交":
            message += "，请先核对渠道记录，避免重复计费"
        update(database, task, "paused" if remote_id else "failed", error=message, remote_id=remote_id)
    finally:
        temporary.unlink(missing_ok=True)


class VideoQueue:
    """A slot covers upload through download, including remote processing time."""

    def __init__(self):
        self.limit = 1
        self.active = 0
        self.condition = asyncio.Condition()

    async def run(self, app, args):
        async with self.condition:
            await self.condition.wait_for(lambda: self.active < self.limit)
            self.active += 1
        try:
            await run_video(app.state.database, *args, pool=app.state.video_pool)
        finally:
            async with self.condition:
                self.active -= 1
                self.condition.notify(1)


async def schedule(app, channel_id, jobs, concurrency=None):
    queue = app.state.video_queues.setdefault(channel_id, VideoQueue())
    async with queue.condition:
        if concurrency is not None:
            queue.limit = concurrency
            queue.condition.notify_all()
        for args in jobs:
            job = asyncio.create_task(queue.run(app, args))
            app.state.video_jobs.add(job)
            job.add_done_callback(app.state.video_jobs.discard)
