import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from backend.db.migrations import apply_migrations


@contextmanager
def connect(database: Path) -> Iterator[sqlite3.Connection]:
    """数据库连接入口"""
    with closing(sqlite3.connect(database, check_same_thread=False)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        yield db


def initialize_database(database: Path) -> None:
    """初始化数据库 apply migration"""
    database.parent.mkdir(parents=True, exist_ok=True)
    with connect(database) as db:
        db.execute("PRAGMA journal_mode = WAL")
        apply_migrations(db)


def check_database(db: sqlite3.Connection) -> None:
    """查看元数据以check数据库正常"""
    db.execute("PRAGMA schema_version").fetchone()
