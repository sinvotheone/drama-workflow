import sqlite3

from backend.config import DEFAULT_REWRITE_PROMPT


def apply_migrations(db: sqlite3.Connection) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            _create_settings(db)
            db.execute("PRAGMA user_version = 1")
        if version < 2:
            _migrate_model_channels(db)
            db.execute("PRAGMA user_version = 2")
        if version < 3:
            _create_projects(db)
            db.execute("PRAGMA user_version = 3")
        if version < 4:
            _separate_project_sources(db)
            db.execute("PRAGMA user_version = 4")
        if version < 5:
            _create_workbench(db)
            db.execute("PRAGMA user_version = 5")


def _create_settings(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE model_settings (
            kind TEXT PRIMARY KEY,
            base_url TEXT NOT NULL,
            model TEXT NOT NULL,
            api_key TEXT NOT NULL DEFAULT ''
        )
    """)
    db.execute("""
        CREATE TABLE prompt_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            stage TEXT NOT NULL,
            content TEXT NOT NULL
        )
    """)
    if DEFAULT_REWRITE_PROMPT.is_file():
        db.execute(
            "INSERT INTO prompt_templates (name, stage, content) VALUES (?, ?, ?)",
            ("小说转剧本 · 工作台版", "rewrite", DEFAULT_REWRITE_PROMPT.read_text(encoding="utf-8-sig")),
        )


def _migrate_model_channels(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE model_channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('text', 'image', 'video')),
            base_url TEXT NOT NULL,
            api_key TEXT NOT NULL DEFAULT ''
        )
    """)
    db.execute("""
        CREATE TABLE model_channel_models (
            channel_id INTEGER NOT NULL REFERENCES model_channels(id) ON DELETE CASCADE,
            model TEXT NOT NULL,
            position INTEGER NOT NULL,
            PRIMARY KEY (channel_id, model)
        )
    """)
    db.execute("""
        INSERT INTO model_channels (name, kind, base_url, api_key)
        SELECT CASE kind
            WHEN 'text' THEN '文本渠道'
            WHEN 'image' THEN '图片渠道'
            WHEN 'video' THEN '视频渠道'
        END, kind, base_url, api_key FROM model_settings
    """)
    db.execute("""
        INSERT INTO model_channel_models (channel_id, model, position)
        SELECT c.id, s.model, 0 FROM model_settings s JOIN model_channels c ON c.kind = s.kind
        WHERE s.model != ''
    """)
    db.execute("DROP TABLE model_settings")


def _create_projects(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            source_name TEXT NOT NULL,
            encoding TEXT NOT NULL,
            source TEXT NOT NULL,
            char_count INTEGER NOT NULL,
            chapter_count INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    db.execute("""
        CREATE TABLE project_chapters (
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            position INTEGER NOT NULL,
            title TEXT NOT NULL,
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            PRIMARY KEY (project_id, position)
        )
    """)


def _separate_project_sources(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE project_sources (
            project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            source TEXT NOT NULL
        )
    """)
    db.execute("""
        INSERT INTO project_sources (project_id, source)
        SELECT id, source FROM projects
    """)
    db.execute("ALTER TABLE projects DROP COLUMN source")


def _create_workbench(db: sqlite3.Connection) -> None:
    db.execute("""
        ALTER TABLE projects ADD COLUMN current_step TEXT NOT NULL DEFAULT 'novel_split'
        CHECK (current_step IN ('novel_split', 'script_rewrite', 'assets', 'storyboard', 'video'))
    """)
    db.execute("ALTER TABLE projects ADD COLUMN current_chapter INTEGER NOT NULL DEFAULT 0")
    db.execute("ALTER TABLE projects ADD COLUMN layout_version INTEGER NOT NULL DEFAULT 1")
    db.execute("""
        CREATE TABLE project_prompt_selections (
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            stage TEXT NOT NULL,
            prompt_id INTEGER NOT NULL REFERENCES prompt_templates(id) ON DELETE CASCADE,
            PRIMARY KEY (project_id, stage)
        )
    """)
    db.execute("""
        CREATE TABLE chapter_drafts (
            project_id INTEGER NOT NULL,
            position INTEGER NOT NULL,
            revision INTEGER NOT NULL,
            has_script INTEGER GENERATED ALWAYS AS (script != '') STORED,
            asset_count INTEGER GENERATED ALWAYS AS (json_array_length(assets)) STORED,
            shot_count INTEGER GENERATED ALWAYS AS (json_array_length(shots)) STORED,
            script TEXT NOT NULL,
            assets TEXT NOT NULL,
            shots TEXT NOT NULL,
            PRIMARY KEY (project_id, position),
            FOREIGN KEY (project_id, position)
                REFERENCES project_chapters(project_id, position) ON UPDATE CASCADE ON DELETE CASCADE
        )
    """)
