import sqlite3

SUMMARY_FIELDS = (
    "id, title, source_name, encoding, char_count, chapter_count, created_at, "
    "current_step, current_chapter, layout_version"
)


def list_projects(db: sqlite3.Connection):
    return [
        dict(row)
        for row in db.execute(f"SELECT {SUMMARY_FIELDS} FROM projects ORDER BY id DESC")
    ]


def get_project(db: sqlite3.Connection, project_id: int):
    row = db.execute(f"""
        SELECT {SUMMARY_FIELDS}, project_sources.source
        FROM projects
        JOIN project_sources ON project_sources.project_id = projects.id
        WHERE projects.id = ?
    """, (project_id,)).fetchone()
    if row is None:
        return None
    chapters = db.execute("""
        SELECT c.title, c.start_line, c.end_line, COALESCE(d.revision, 0) AS revision,
               COALESCE(d.has_script, 0) AS has_script,
               COALESCE(d.asset_count, 0) AS asset_count,
               COALESCE(d.shot_count, 0) AS shot_count
        FROM project_chapters c
        LEFT JOIN chapter_drafts d USING (project_id, position)
        WHERE c.project_id = ? ORDER BY c.position
    """, (project_id,))
    prompts = db.execute("""
        SELECT s.stage, s.prompt_id FROM project_prompt_selections s
        JOIN prompt_templates t ON t.id = s.prompt_id AND t.stage = s.stage
        WHERE s.project_id = ?
    """, (project_id,))
    return {
        **dict(row), "chapters": [dict(chapter) for chapter in chapters],
        "prompt_ids": dict(prompts),
    }


def create_project(
    db: sqlite3.Connection, *, title: str, source_name: str, encoding: str,
    source: str, char_count: int, chapters: list[tuple[str, int, int]],
):
    with db:
        row = db.execute(f"""
            INSERT INTO projects (title, source_name, encoding, char_count, chapter_count)
            VALUES (?, ?, ?, ?, ?)
            RETURNING {SUMMARY_FIELDS}
        """, (title, source_name, encoding, char_count, len(chapters))).fetchone()
        db.execute(
            "INSERT INTO project_sources (project_id, source) VALUES (?, ?)",
            (row["id"], source),
        )
        _insert_chapters(db, row["id"], chapters)
    return dict(row)


def _insert_chapters(db: sqlite3.Connection, project_id: int, chapters: list[tuple[str, int, int]]):
    db.executemany("""
        INSERT INTO project_chapters (project_id, position, title, start_line, end_line)
        VALUES (?, ?, ?, ?, ?)
    """, [(project_id, position, *chapter) for position, chapter in enumerate(chapters)])


def replace_chapters(db: sqlite3.Connection, project_id: int, version: int,
                     current_chapter: int, chapters: list[tuple[str, int, int]]) -> bool:
    # Positions may move. An existing draft must keep exactly the same source lines.
    new_ranges = {(start, end) for _, start, end in chapters}
    with db:
        db.execute("BEGIN IMMEDIATE")
        protected = {
            (row["start_line"], row["end_line"]): row["position"]
            for row in db.execute("""
                SELECT position, start_line, end_line FROM project_chapters
                JOIN chapter_drafts USING (project_id, position) WHERE project_id = ?
            """, (project_id,))
        }
        if not new_ranges.issuperset(protected):
            return False
        updated = db.execute("""
            UPDATE projects SET chapter_count = ?, current_chapter = ?,
                current_step = 'novel_split', layout_version = layout_version + 1
            WHERE id = ? AND layout_version = ?
        """, (len(chapters), current_chapter, project_id, version))
        if not updated.rowcount:
            return False

        # Reserve negative positions inside this transaction to avoid primary key collisions.
        # ON UPDATE CASCADE moves the corresponding drafts along with their chapters.
        db.execute("""
            DELETE FROM project_chapters AS c WHERE project_id = ? AND NOT EXISTS (
                SELECT 1 FROM chapter_drafts d WHERE d.project_id = c.project_id AND d.position = c.position
            )
        """, (project_id,))
        db.execute("UPDATE project_chapters SET position = -position - 1 WHERE project_id = ?", (project_id,))
        for index, (title, start, end) in enumerate(chapters):
            old = protected.get((start, end))
            if old is None:
                db.execute("""
                    INSERT INTO project_chapters (project_id, position, title, start_line, end_line)
                    VALUES (?, ?, ?, ?, ?)
                """, (project_id, index, title, start, end))
            else:
                db.execute("""
                    UPDATE project_chapters SET position = ?, title = ?
                    WHERE project_id = ? AND position = ?
                """, (index, title, project_id, -old - 1))
    return True
