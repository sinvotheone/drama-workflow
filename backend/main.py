from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.api import health, images, model_channels, projects, storage, storyboard
from backend.config import DATABASE, FRONTEND
from backend.db.database import connect, initialize_database
from backend.services.storage import initialize_storage


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.image_queues = {}
    initialize_database(app.state.database)
    with connect(app.state.database) as db:
        initialize_storage(db)
        with db:
            db.execute("""
                UPDATE assets SET status = 'failed', generation_error = '服务已重启，请核对渠道记录后再试',
                                  updated_at = CURRENT_TIMESTAMP WHERE status IN ('queued', 'generating')
            """)
    yield


def create_app(database: Path = DATABASE) -> FastAPI:
    app = FastAPI(title="Drama Studio", lifespan=lifespan)
    app.state.database = database
    app.include_router(health.router)
    app.include_router(model_channels.router)
    app.include_router(projects.router)
    app.include_router(storyboard.router)
    app.include_router(images.router)
    app.include_router(storage.router)

    if (FRONTEND / "index.html").is_file():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return app


app = create_app()


if __name__ == "__main__":
    config = uvicorn.Config(app, host="127.0.0.1", port=0)
    with config.bind_socket() as server_socket:
        print(server_socket.getsockname()[1], flush=True)
        uvicorn.Server(config).run(sockets=[server_socket])
