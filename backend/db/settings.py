import sqlite3


def list_prompts(db: sqlite3.Connection):
    return [
        dict(row)
        for row in db.execute("SELECT id, name, stage, content FROM prompt_templates ORDER BY id")
    ]


def create_prompt(db: sqlite3.Connection, *, name: str, stage: str, content: str):
    with db:
        row = db.execute("""
            INSERT INTO prompt_templates (name, stage, content) VALUES (?, ?, ?)
            RETURNING id, name, stage, content
        """, (name, stage, content)).fetchone()
    return dict(row)


def update_prompt(
    db: sqlite3.Connection, prompt_id: int, *, name: str, stage: str, content: str,
):
    with db:
        row = db.execute("""
            UPDATE prompt_templates SET name = ?, stage = ?, content = ? WHERE id = ?
            RETURNING id, name, stage, content
        """, (name, stage, content, prompt_id)).fetchone()
    return dict(row) if row is not None else None


def delete_prompt(db: sqlite3.Connection, prompt_id: int) -> None:
    with db:
        db.execute("DELETE FROM prompt_templates WHERE id = ?", (prompt_id,))
