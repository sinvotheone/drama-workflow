from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.api.dependencies import DatabaseConnection
from backend.services.storage import (
    data_dir, jianying_drafts_dir, projects_dir, set_jianying_drafts_dir, set_projects_dir,
)

router = APIRouter(prefix="/api/settings/storage")


class StorageInput(BaseModel):
    projects_dir: str | None


class JianyingStorageInput(BaseModel):
    jianying_drafts_dir: str | None


@router.get("")
def read_storage(db: DatabaseConnection):
    base = data_dir(db)
    return {"data_dir": str(base), "projects_dir": str(projects_dir(db)), "default_dir": str(base / "projects"),
            "jianying_drafts_dir": jianying_drafts_dir(db)}


@router.put("")
def save_storage(settings: StorageInput, db: DatabaseConnection):
    try:
        set_projects_dir(db, settings.projects_dir)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(422, "无法写入该目录，请检查磁盘和文件夹权限") from exc
    return read_storage(db)


@router.put("/jianying")
def save_jianying_storage(settings: JianyingStorageInput, db: DatabaseConnection):
    try:
        set_jianying_drafts_dir(db, settings.jianying_drafts_dir)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(422, "剪映草稿目录不可写，请检查磁盘和文件夹权限") from exc
    return read_storage(db)
