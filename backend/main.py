from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.api import health, model_channels, projects, settings, workflow
from backend.config import DATABASE, FRONTEND
from backend.db.database import initialize_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database(app.state.database)
    yield


def create_app(database: Path = DATABASE) -> FastAPI:
    app = FastAPI(title="Drama Studio", lifespan=lifespan)
    app.state.database = database
    app.include_router(health.router)
    app.include_router(settings.router)
    app.include_router(model_channels.router)
    app.include_router(projects.router)
    app.include_router(workflow.router)

    if (FRONTEND / "index.html").is_file():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return app


app = create_app()


if __name__ == "__main__":
    config = uvicorn.Config(app, host="127.0.0.1", port=0)
    with config.bind_socket() as server_socket:
        print(server_socket.getsockname()[1], flush=True)
        uvicorn.Server(config).run(sockets=[server_socket])
