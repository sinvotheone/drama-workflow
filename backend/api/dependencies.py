import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request

from backend.db.database import connect


def get_database(request: Request) -> Iterator[sqlite3.Connection]:
    # database为自定义名 在main.py新建app时挂载
    with connect(request.app.state.database) as db:
        yield db

DatabaseConnection = Annotated[sqlite3.Connection, Depends(get_database)]
"""数据库获取入口 依赖于get_database"""