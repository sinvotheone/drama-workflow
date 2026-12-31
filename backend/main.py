import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.requests import Request

from backend.api import asset_references, tasks, voices, health, images, jianying, model_channels, projects, storage, storyboard, videos, runtime, video_styles
from backend.plugins.registry import VideoRegistry
from backend.services.runtime import read_settings
from backend.services.video_tasks import Stages
from backend.uploaders import UploadManager
from backend.config import DATABASE, FRONTEND
from backend.db.database import connect, initialize_database
from backend.services.storage import initialize_storage
from backend.services.app_logging import close_logging, configure_logging, get_logger


logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(app.state.database.parent)
    try:
        async with application_lifespan(app):
            yield
    except Exception:
        logger.exception("Backend lifecycle failed")
        raise
    finally:
        close_logging(app.state.database.parent)


@asynccontextmanager
async def application_lifespan(app: FastAPI):
    app.state.image_queues = {}
    app.state.video_jobs = set()
    app.state.video_queues = {}
    app.state.video_pool = ThreadPoolExecutor(max_workers=128, thread_name_prefix="video")
    initialize_database(app.state.database)
    with connect(app.state.database) as db:
        initialize_storage(db)
        settings = read_settings(db)
        app.state.stages = Stages()
        await app.state.stages.configure(settings)
        app.state.uploaders = UploadManager(app.state.database, settings)
        app.state.video_plugins = VideoRegistry(app.state.database.parent / "plugins", app.state.uploaders)
        with db:
            db.execute("""
                UPDATE image_tasks SET status='failed', error='服务已重启，请核对渠道记录后再试'
                WHERE status IN ('queued','generating')
            """)
            db.execute("""
                UPDATE assets SET status = 'failed', generation_error = '服务已重启，请核对渠道记录后再试',
                                  updated_at = CURRENT_TIMESTAMP WHERE status IN ('queued', 'generating')
            """)
            db.execute("""
                UPDATE video_tasks SET status = CASE WHEN remote_id IS NULL THEN 'failed' ELSE 'paused' END,
                       error = '服务已重启，请核对渠道记录或继续查询'
                WHERE status IN ('queued', 'uploading', 'submitting', 'running', 'downloading')
            """)
    try:
        yield
    finally:
        jobs = list(app.state.video_jobs)
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        app.state.video_pool.shutdown(wait=False, cancel_futures=True)


def create_app(database: Path = DATABASE) -> FastAPI:
    """生命周期 指定数据库路径 注册路由"""
    app = FastAPI(title="Drama Studio", lifespan=lifespan)
    app.state.database = database

    @app.middleware("http")
    async def log_server_errors(request: Request, call_next):
        try:
            response = await call_next(request)
        except Exception:
            route = getattr(request.scope.get("route"), "path", "<unmatched>")
            logger.exception("Unhandled request error method=%s route=%s", request.method, route)
            raise
        if response.status_code >= 500:
            route = getattr(request.scope.get("route"), "path", "<unmatched>")
            logger.error("Server error method=%s route=%s status=%s",
                         request.method, route, response.status_code)
        return response
    app.include_router(tasks.router)
    app.include_router(health.router)
    app.include_router(model_channels.router)
    app.include_router(projects.router)
    app.include_router(storyboard.router)
    app.include_router(videos.router)
    app.include_router(jianying.router)
    app.include_router(images.router)
    app.include_router(asset_references.router)
    app.include_router(voices.router)
    app.include_router(storage.router)
    app.include_router(runtime.router)
    app.include_router(video_styles.router)

    if (FRONTEND / "index.html").is_file():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return app


app = create_app()


if __name__ == "__main__":
    config = uvicorn.Config(app, host="127.0.0.1", port=0)
    with config.bind_socket() as server_socket:
        print(server_socket.getsockname()[1], flush=True)
        uvicorn.Server(config).run(sockets=[server_socket])
