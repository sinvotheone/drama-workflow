import sqlite3

from backend.schemas.projects import ProjectInput


def list_projects(db: sqlite3.Connection):
    rows = db.execute("""
        SELECT id, title, created_at, asset_name, storyboard_name
        FROM projects JOIN project_documents ON project_id = id
        ORDER BY id DESC
    """)
    return [dict(row) for row in rows]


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
    return {**dict(row), "asset_name": project.asset.name, "storyboard_name": project.storyboard.name}


def get_project(db: sqlite3.Connection, project_id: int):
    row = db.execute("""
        SELECT id, title, created_at, asset_name, asset_content, storyboard_name, storyboard_content
        FROM projects JOIN project_documents ON project_id = id WHERE id = ?
    """, (project_id,)).fetchone()
    return dict(row) if row else None
