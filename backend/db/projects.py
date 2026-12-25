import sqlite3

from backend.schemas.projects import ProjectInput
from backend.services.storage import data_dir, project_folder


def list_projects(db: sqlite3.Connection):
    rows = db.execute("""
        SELECT id, title, created_at, storage_path, asset_name, storyboard_name
        FROM projects JOIN project_documents ON project_id = id
        ORDER BY id DESC
    """)
    base = data_dir(db)
    return [dict(row) | {"storage_path": str(base / row["storage_path"])} for row in rows]


def create_project(db: sqlite3.Connection, project: ProjectInput):
    with db:
        row = db.execute("""
            INSERT INTO projects (title) VALUES (?)
            RETURNING id, title, created_at
        """, (project.title,)).fetchone()
        db.execute("""
            INSERT INTO project_documents (project_id, asset_name, asset_content, storyboard_name, storyboard_content)
            VALUES (?, ?, ?, ?, ?)
        """, (row["id"], project.asset.name, project.asset.content, project.storyboard.name, project.storyboard.content))
        with project_folder(db, row["id"], project.asset.content, project.storyboard.content) as folder:
            db.commit()
    return {**dict(row), "asset_name": project.asset.name, "storyboard_name": project.storyboard.name,
            "storage_path": str(folder)}


def get_project(db: sqlite3.Connection, project_id: int):
    row = db.execute("""
        SELECT id, title, created_at, storage_path, asset_name, asset_content, storyboard_name, storyboard_content
        FROM projects JOIN project_documents ON project_id = id WHERE id = ?
    """, (project_id,)).fetchone()
    return dict(row) | {"storage_path": str(data_dir(db) / row["storage_path"])} if row else None


def get_library_source(db: sqlite3.Connection, project_id: int):
    return db.execute("""
        SELECT title, assets_json, CASE WHEN assets_json IS NULL THEN asset_content END AS source
        FROM projects JOIN project_documents ON project_id = id WHERE id = ?
    """, (project_id,)).fetchone()


def save_library(db: sqlite3.Connection, project_id: int, assets_json: str):
    with db:
        db.execute("""
            UPDATE project_documents SET assets_json = ?
            WHERE project_id = ? AND assets_json IS NULL
        """, (assets_json, project_id))
