import sqlite3

from backend.db.assets import import_assets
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
        import_assets(db, row["id"], project.asset.content)
        with project_folder(db, row["id"], row["title"], project.asset.content, project.storyboard.content) as folder:
            db.commit()
    return {**dict(row), "asset_name": project.asset.name, "storyboard_name": project.storyboard.name,
            "storage_path": str(folder)}


def get_project(db: sqlite3.Connection, project_id: int):
    row = db.execute("""
        SELECT id, title, created_at, storage_path, asset_name, asset_content, storyboard_name, storyboard_content
        FROM projects JOIN project_documents ON project_id = id WHERE id = ?
    """, (project_id,)).fetchone()
    return dict(row) | {"storage_path": str(data_dir(db) / row["storage_path"])} if row else None
