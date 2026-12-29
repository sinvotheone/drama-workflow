import re
import sqlite3
from pathlib import Path

from backend.db.assets import import_assets

SCHEMA_VERSION = 24


def apply_migrations(db: sqlite3.Connection) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == SCHEMA_VERSION:
            return
        if version > SCHEMA_VERSION:
            raise RuntimeError("数据库版本高于当前程序版本")
        if version < 7:
            _upgrade_to_v7(db)
        if version < 8:
            db.execute("ALTER TABLE projects ADD COLUMN storage_path TEXT")
            db.execute("""
                CREATE TABLE storage_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    projects_dir TEXT NOT NULL
                )
            """)
        if version < 9:
            db.execute("ALTER TABLE project_documents ADD COLUMN assets_json TEXT")
        if version < 10:
            db.execute("ALTER TABLE model_channels ADD COLUMN protocol_id TEXT")
            db.execute("UPDATE model_channels SET protocol_id = 'gpt_image_json' WHERE kind = 'image'")
        if version < 11:
            _upgrade_to_v11(db)
        if version < 12:
            db.execute("ALTER TABLE assets ADD COLUMN generation_error TEXT")
        if version < 13:
            _upgrade_to_v13(db)
        if version < 14:
            db.execute("""
                CREATE TABLE storyboard_choices (
                    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    label TEXT NOT NULL,
                    asset_ids TEXT NOT NULL,
                    PRIMARY KEY (project_id, position, kind, label)
                )
            """)
        if version < 15:
            db.execute("""
                CREATE TABLE video_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    protocol_id TEXT NOT NULL,
                    base_url TEXT NOT NULL,
                    model TEXT NOT NULL,
                    snapshot TEXT NOT NULL,
                    status TEXT NOT NULL,
                    remote_id TEXT,
                    error TEXT,
                    video_path TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            db.execute("""CREATE UNIQUE INDEX one_active_video ON video_tasks(project_id, position)
                          WHERE status IN ('uploading', 'submitting', 'running', 'downloading')""")
        if version < 16:
            db.execute("DROP INDEX IF EXISTS one_active_video")
            db.execute("""CREATE UNIQUE INDEX one_active_video ON video_tasks(project_id, position)
                          WHERE status IN ('queued', 'uploading', 'submitting', 'running', 'downloading')""")
        if version < 17:
            db.execute("""CREATE TABLE runtime_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1), config TEXT NOT NULL,
                access_key TEXT NOT NULL, secret_key TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE upload_cache (
                provider TEXT NOT NULL, account_id TEXT NOT NULL, file_hash TEXT NOT NULL,
                object_key TEXT, url TEXT NOT NULL, expires_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
                PRIMARY KEY (provider, account_id, file_hash)
            )""")
        if version < 18:
            db.execute("""CREATE TABLE storyboard_prompts (
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                position INTEGER NOT NULL, content TEXT NOT NULL,
                PRIMARY KEY (project_id, position)
            )""")
        if version < 19:
            db.execute("""CREATE TABLE video_styles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                prompt TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 0 CHECK(active IN (0,1))
            )""")
            db.execute("CREATE UNIQUE INDEX one_active_style ON video_styles(active) WHERE active=1")
            db.execute("INSERT INTO video_styles(name, prompt) VALUES(?, ?)", (
                "仿真人",
                "超写实环境摄影，物理级光影渲染。单一主光源方向，真实的光线衰减，精准的接触阴影（Contact Shadows）与环境光遮蔽（AO）。"
                "低雾度，空气通透清澈，局部微对比度强烈（Micro-contrast），无全局泛灰。PBR真实材质质感，高光滚降自然，阴影深邃但保留纹理细节。"
                "中饱和度，色彩分离清晰，无纯黑纯白。35mm/50mm全画幅镜头，RAW照片质感，高动态范围（非平HDR），胶片微颗粒，8K超高清，纪实摄影感，非CG，非3D渲染。",
            ))
        if version < 20:
            db.execute("ALTER TABLE assets ADD COLUMN audio_path TEXT")
            db.execute("ALTER TABLE assets ADD COLUMN audio_seconds REAL")
        if version < 21:
            db.execute("""CREATE TABLE image_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
                channel_id INTEGER, protocol_id TEXT, base_url TEXT, model TEXT,
                snapshot TEXT NOT NULL, status TEXT NOT NULL, error TEXT, image_path TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
            db.execute("CREATE INDEX image_task_asset ON image_tasks(asset_id, id)")
            db.execute("CREATE INDEX image_task_status ON image_tasks(status)")
            db.execute("CREATE INDEX video_task_status ON video_tasks(status)")
            db.execute("""INSERT INTO image_tasks(asset_id, snapshot, status, image_path, created_at)
                          SELECT asset_id, json_object('prompt',prompt), 'completed', image_path, created_at
                          FROM asset_images ORDER BY id""")
            db.execute("""INSERT INTO image_tasks(asset_id, snapshot, status, error, created_at)
                          SELECT id, json_object('prompt',prompt), status, generation_error, updated_at
                          FROM assets WHERE status IN ('failed','queued','generating')""")
        if version < 22:
            db.execute("ALTER TABLE video_tasks ADD COLUMN selected INTEGER NOT NULL DEFAULT 0")
            db.execute("""CREATE UNIQUE INDEX selected_video ON video_tasks(project_id, position)
                          WHERE selected=1""")
            db.execute("""UPDATE video_tasks SET selected=1 WHERE id IN (
                SELECT MIN(id) FROM video_tasks WHERE status='completed' AND video_path IS NOT NULL
                GROUP BY project_id,position
            )""")
        if version < 23:
            db.execute("""CREATE TABLE jianying_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1), drafts_dir TEXT NOT NULL
            )""")
        if version < 24:
            db.execute("""ALTER TABLE model_channels ADD COLUMN max_reference_images INTEGER
                          NOT NULL DEFAULT 4 CHECK(max_reference_images BETWEEN 0 AND 128)""")
            db.execute("""CREATE TABLE asset_references (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
                path TEXT NOT NULL,
                name TEXT NOT NULL,
                mime TEXT NOT NULL,
                removed INTEGER NOT NULL DEFAULT 0
            )""")
            db.execute("CREATE INDEX asset_references_owner ON asset_references(asset_id, id)")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("数据库关联校验失败，已取消升级")
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _upgrade_to_v7(db: sqlite3.Connection) -> None:
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    if "projects" in tables:
        db.execute("ALTER TABLE projects RENAME TO legacy_projects")
    if "project_documents" in tables:
        db.execute("ALTER TABLE project_documents RENAME TO legacy_documents")
    _create_tables(db)
    if "project_documents" in tables:
        db.execute("""
            INSERT INTO projects (id, title, created_at)
            SELECT id, title, created_at FROM legacy_projects JOIN legacy_documents ON project_id = id
        """)
        db.execute("""
            INSERT INTO project_documents (project_id, asset_name, asset_content, storyboard_name, storyboard_content)
            SELECT project_id, asset_name, asset_content, storyboard_name, storyboard_content FROM legacy_documents
        """)
        db.execute("DROP TABLE legacy_documents")

    # Keep populated legacy tables and their parents intact. Only remove unused tables.
    for table in ("project_prompt_selections", "chapter_drafts", "project_chapters",
                  "project_sources", "prompt_templates"):
        if table in tables and not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
            db.execute(f"DROP TABLE {table}")
    if "projects" in tables and not db.execute("""
        SELECT 1 FROM legacy_projects WHERE id NOT IN (SELECT id FROM projects) LIMIT 1
    """).fetchone():
        references = db.execute("""
            SELECT 1 FROM sqlite_schema AS s, pragma_foreign_key_list(s.name) AS fk
            WHERE s.type = 'table' AND fk."table" = 'legacy_projects' LIMIT 1
        """).fetchone()
        if not references:
            db.execute("DROP TABLE legacy_projects")


def _create_tables(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    db.execute("""
        CREATE TABLE project_documents (
            project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            asset_name TEXT NOT NULL,
            asset_content TEXT NOT NULL,
            storyboard_name TEXT NOT NULL,
            storyboard_content TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS model_channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('image', 'video')),
            base_url TEXT NOT NULL,
            api_key TEXT NOT NULL DEFAULT ''
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS model_channel_models (
            channel_id INTEGER NOT NULL REFERENCES model_channels(id) ON DELETE CASCADE,
            model TEXT NOT NULL,
            position INTEGER NOT NULL,
            PRIMARY KEY (channel_id, model)
        )
    """)


def _upgrade_to_v11(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            asset_code TEXT NOT NULL,
            asset_type TEXT NOT NULL CHECK (asset_type IN ('scene', 'prop', 'character')),
            name TEXT NOT NULL,
            variant TEXT,
            prompt TEXT NOT NULL,
            prompt_lines TEXT NOT NULL,
            position INTEGER NOT NULL,
            image_path TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (project_id, asset_code),
            UNIQUE (project_id, position)
        )
    """)
    db.execute("ALTER TABLE project_documents ADD COLUMN asset_error TEXT")
    projects = db.execute("SELECT project_id FROM project_documents").fetchall()
    for (project_id,) in projects:
        source, cached = db.execute("""
            SELECT CASE WHEN assets_json IS NULL THEN asset_content ELSE '' END, assets_json
            FROM project_documents WHERE project_id = ?
        """, (project_id,)).fetchone()
        import_assets(db, project_id, source, cached)
    db.execute("ALTER TABLE project_documents DROP COLUMN assets_json")


def _upgrade_to_v13(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE asset_images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
            image_path TEXT NOT NULL,
            prompt TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (asset_id, image_path)
        )
    """)
    # Earlier versions kept all files but only stored the most recent path.
    base = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
    for project_id, folder in db.execute("SELECT id, storage_path FROM projects WHERE storage_path IS NOT NULL"):
        files = []
        try:
            for file in (base / folder / "images").iterdir():
                match = re.fullmatch(r"(\d{1,18})-[0-9a-f]{32}\.(?:png|jpg|webp)", file.name)
                if match and not file.is_symlink() and file.is_file():
                    files.append((file.stat().st_mtime, int(match[1]), "images/" + file.name))
        except OSError:
            # A custom project directory may be offline. Keep its database paths below.
            pass
        db.executemany("""
            INSERT INTO asset_images (asset_id, image_path, created_at)
            SELECT id, ?, datetime(?, 'unixepoch') FROM assets WHERE id = ? AND project_id = ?
        """, [(path, timestamp, asset_id, project_id) for timestamp, asset_id, path in sorted(files)])
    db.execute("""
        INSERT OR IGNORE INTO asset_images (asset_id, image_path, created_at)
        SELECT id, image_path, updated_at FROM assets WHERE image_path IS NOT NULL
    """)
