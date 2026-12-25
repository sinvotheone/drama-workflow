from fastapi import APIRouter

from backend.api.dependencies import DatabaseConnection
from backend.db.database import check_database

router = APIRouter(prefix="/api")


@router.get("/health")
def health(db: DatabaseConnection):
    """check health"""
    check_database(db)
    return {"status": "ok", "database": "sqlite"}
