import json
import sqlite3


def move_to(db: sqlite3.Connection, project_id: int, step: str, position: int, version: int) -> bool:
    with db:
        result = db.execute("""
            UPDATE projects SET current_step = ?, current_chapter = ?
            WHERE id = ? AND layout_version = ? AND EXISTS (
                SELECT 1 FROM project_chapters WHERE project_id = ? AND position = ?
            )
        """, (step, position, project_id, version, project_id, position))
    return result.rowcount == 1


def select_prompt(db: sqlite3.Connection, project_id: int, stage: str, prompt_id: int | None) -> bool:
    with db:
        if prompt_id is None:
            db.execute("DELETE FROM project_prompt_selections WHERE project_id = ? AND stage = ?",
                       (project_id, stage))
            return db.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is not None
        result = db.execute("""
            INSERT INTO project_prompt_selections (project_id, stage, prompt_id)
            SELECT p.id, t.stage, t.id FROM projects p, prompt_templates t
            WHERE p.id = ? AND t.id = ? AND t.stage = ?
            ON CONFLICT (project_id, stage) DO UPDATE SET prompt_id = excluded.prompt_id
        """, (project_id, prompt_id, stage))
    return result.rowcount == 1


def get_draft(db: sqlite3.Connection, project_id: int, position: int):
    row = db.execute("""
        SELECT p.layout_version, d.revision, d.script, d.assets, d.shots
        FROM projects p JOIN project_chapters c ON p.id = c.project_id
        LEFT JOIN chapter_drafts d ON d.project_id = p.id AND d.position = c.position
        WHERE p.id = ? AND c.position = ?
    """, (project_id, position)).fetchone()
    if row is None:
        return None
    return {
        "layout_version": row["layout_version"], "revision": row["revision"] or 0,
        "script": row["script"] or "", "assets": json.loads(row["assets"] or "[]"),
        "shots": json.loads(row["shots"] or "[]"),
    }


def save_draft(db: sqlite3.Connection, project_id: int, position: int, *,
               layout_version: int, revision: int, script: str, assets: list, shots: list) -> bool:
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("""
            SELECT COALESCE(d.revision, 0) FROM project_chapters c
            JOIN projects p ON p.id = c.project_id
            LEFT JOIN chapter_drafts d USING (project_id, position)
            WHERE c.project_id = ? AND c.position = ? AND p.layout_version = ?
        """, (project_id, position, layout_version)).fetchone()
        if current is None or current[0] != revision:
            return False
        db.execute("""
            INSERT INTO chapter_drafts (project_id, position, revision, script, assets, shots)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (project_id, position) DO UPDATE SET
                revision = excluded.revision, script = excluded.script,
                assets = excluded.assets, shots = excluded.shots
        """, (project_id, position, revision + 1, script,
              json.dumps(assets, ensure_ascii=False), json.dumps(shots, ensure_ascii=False)))
    return True
