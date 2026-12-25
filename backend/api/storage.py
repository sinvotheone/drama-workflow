from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.api.dependencies import DatabaseConnection
from backend.services.storage import data_dir, projects_dir, set_projects_dir

router = APIRouter(prefix="/api/settings/storage")


class StorageInput(BaseModel):
    projects_dir: str | None


@router.get("")
def read_storage(db: DatabaseConnection):
    base = data_dir(db)
    return {"data_dir": str(base), "projects_dir": str(projects_dir(db)), "default_dir": str(base / "projects")}


@router.put("")
def save_storage(settings: StorageInput, db: DatabaseConnection):
    try:
        set_projects_dir(db, settings.projects_dir)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(422, "无法写入该目录，请检查磁盘和文件夹权限") from exc
    return read_storage(db)
