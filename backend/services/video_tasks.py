import asyncio
import time
import random
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from backend.db.database import connect
from backend.plugins import VideoPlugin, VideoRequest
from backend.services.app_logging import get_logger


logger = get_logger(__name__)


def update(database, task, status, *, remote_id=None, error=None, path=None):
    with connect(database) as db, db:
        db.execute("""
            UPDATE video_tasks SET status = ?, remote_id = COALESCE(?, remote_id),
                error = ?, video_path = ? WHERE id = ?
        """, (status, remote_id, error, path, task))
        if status == "completed" and path:
            db.execute("""UPDATE video_tasks AS t SET selected=1 WHERE id=? AND NOT EXISTS (
                SELECT 1 FROM video_tasks WHERE project_id=t.project_id AND position=t.position AND selected=1
            )""", (task,))


async def run_video(database: Path, folder: Path, task: int, position: int, plugin: VideoPlugin,
                    request: VideoRequest | None, remote_id: str | None, pool, stages):
    def call(operation, *args):
        return asyncio.get_running_loop().run_in_executor(pool, operation, *args)

    phase = "上传参考素材"
    temporary = folder / "videos" / f".{task}.part"
    try:
        if request is not None:
            async with stages.upload.slot():
                with connect(database) as db, db:
                    if not db.execute("UPDATE video_tasks SET status='uploading' WHERE id=? AND status='queued'",
                                      (task,)).rowcount:
                        return
                media = await call(plugin.prepare_references, request)
            phase = "提交"
            update(database, task, "submitting")
            remote_id = await call(plugin.submit, request, media)
            if not remote_id:
                raise ValueError("缺少任务号")
            update(database, task, "running", remote_id=remote_id)
        phase = "查询"
        deadline = time.monotonic() + stages.settings.poll_timeout
        while time.monotonic() < deadline:
            try:
                async with stages.poll.slot():
                    result = await call(plugin.query, remote_id)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code < 500 and exc.response.status_code != 429:
                    raise
            except httpx.TransportError:
                pass
            else:
                if result.status == "failed":
                    logger.error("Video provider reported failure task_id=%s stage=%s", task, phase)
                    update(database, task, "failed", error=result.error)
                    return
                if result.status == "completed":
                    phase = "下载"
                    update(database, task, "downloading")
                    filename = f"videos/分镜{position + 1:03d}_{task}.mp4"
                    async with stages.download.slot():
                        await call(plugin.download, result, temporary)
                    temporary.replace(folder / filename)
                    update(database, task, "completed", path=filename)
                    return
            interval = stages.settings.poll_interval * random.uniform(0.9, 1.1)
            await asyncio.sleep(min(interval, max(0, deadline - time.monotonic())))
        logger.warning("Video polling timed out task_id=%s", task)
        update(database, task, "paused", error="轮询已达到时间上限，可继续查询")
    except (Exception, SystemExit) as exc:
        detail = f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
        message = f"{phase}失败（{detail}）"
        if phase == "提交":
            message += "，请先核对渠道记录，避免重复计费"
        logger.exception("Video task failed task_id=%s stage=%s detail=%s", task, phase, detail)
        update(database, task, "paused" if remote_id else "failed", error=message, remote_id=remote_id)
    finally:
        temporary.unlink(missing_ok=True)


class VideoQueue:
    """A slot covers upload through download, including remote processing time."""

    def __init__(self):
        self.limit = 1
        self.active = 0
        self.condition = asyncio.Condition()

    async def resize(self, limit):
        async with self.condition:
            self.limit = limit
            self.condition.notify_all()

    @asynccontextmanager
    async def slot(self):
        async with self.condition:
            await self.condition.wait_for(lambda: self.active < self.limit)
            self.active += 1
        try:
            yield
        finally:
            async with self.condition:
                self.active -= 1
                self.condition.notify(1)


class Stages:
    def __init__(self):
        self.upload = VideoQueue()
        self.poll = VideoQueue()
        self.download = VideoQueue()

    async def configure(self, settings):
        self.settings = settings
        await self.upload.resize(settings.upload_concurrency)
        await self.poll.resize(settings.poll_concurrency)
        await self.download.resize(settings.download_concurrency)


async def run_queued(queue, app, args):
    async with queue.slot():
        await run_video(app.state.database, *args, pool=app.state.video_pool, stages=app.state.stages)


async def schedule(app, channel_id, jobs, concurrency=None):
    queue = app.state.video_queues.setdefault(channel_id, VideoQueue())
    async with queue.condition:
        if concurrency is not None:
            queue.limit = concurrency
            queue.condition.notify_all()
        for args in jobs:
            job = asyncio.create_task(run_queued(queue, app, args))
            app.state.video_jobs.add(job)
            job.add_done_callback(app.state.video_jobs.discard)
