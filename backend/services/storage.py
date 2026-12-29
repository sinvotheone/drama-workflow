import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from itertools import count


def data_dir(db: sqlite3.Connection) -> Path:
    """返回数据库文件目录"""
    return Path(db.execute("PRAGMA database_list").fetchone()["file"]).parent


def projects_dir(db: sqlite3.Connection) -> Path:
    """返回项目存储主目录"""
    row = db.execute("SELECT projects_dir FROM storage_settings WHERE id = 1").fetchone()
    return Path(row[0]) if row else data_dir(db) / "projects"


def jianying_drafts_dir(db: sqlite3.Connection) -> str | None:
    row = db.execute("SELECT drafts_dir FROM jianying_settings WHERE id = 1").fetchone()
    return row[0] if row else None


def writable_directory(value: str) -> Path:
    path = Path(value.strip())
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("请选择已存在的文件夹，或填写完整路径")
    path = path.resolve(strict=True)
    with NamedTemporaryFile(dir=path):
        pass
    return path


def set_jianying_drafts_dir(db: sqlite3.Connection, value: str | None):
    with db:
        if value is None:
            db.execute("DELETE FROM jianying_settings")
        else:
            path = writable_directory(value)
            db.execute("INSERT OR REPLACE INTO jianying_settings (id, drafts_dir) VALUES (1, ?)", (str(path),))


def set_projects_dir(db: sqlite3.Connection, value: str | None):
    with db:
        if value is None:
            db.execute("DELETE FROM storage_settings")
            return
        path = writable_directory(value)
        db.execute("INSERT OR REPLACE INTO storage_settings (id, projects_dir) VALUES (1, ?)", (str(path),))


def project_directory_name(title: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .")[:48].rstrip(" .") or "项目"
    if re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]",
                    name.partition(".")[0].rstrip().upper()):
        name = "_" + name
    return name


@contextmanager
def project_folder(db: sqlite3.Connection, project_id: int, title: str, asset: str, storyboard: str):
    root = projects_dir(db)
    default = data_dir(db) / "projects"
    if root == default:
        root.mkdir(exist_ok=True)
    stem = project_directory_name(title)
    for number in count(1):
        folder = root / (stem if number == 1 else f"{stem} ({number})")
        try:
            folder.mkdir()
            break
        except FileExistsError:
            continue
    created = [folder]
    try:
        for name in ("documents", "images", "videos", "exports"):
            directory = folder / name
            directory.mkdir()
            created.append(directory)
        for filename, content in (("assets.md", asset), ("storyboard.md", storyboard)):
            target = folder / "documents" / filename
            with target.open("x", encoding="utf-8", newline="") as stream:
                created.append(target)
                stream.write(content)
        stored = folder.relative_to(data_dir(db)) if root == default else folder
        db.execute("UPDATE projects SET storage_path = ? WHERE id = ?", (str(stored), project_id))
        yield folder
    except BaseException:
        for item in reversed(created):
            try:
                if item.is_dir():
                    item.rmdir()
                else:
                    item.unlink()
            except OSError:
                pass
        raise


def initialize_storage(db: sqlite3.Connection):
    """初始化存储 新建目录 md等"""
    base = data_dir(db)
    for name in ("projects", "logs"):
        (base / name).mkdir(exist_ok=True)
    # A missing path marks a project created before directory management.
    for row in db.execute("SELECT id FROM projects WHERE storage_path IS NULL").fetchall():
        with db:
            db.execute("BEGIN IMMEDIATE")
            documents = db.execute("""
                SELECT title, asset_content, storyboard_content FROM project_documents
                JOIN projects ON id = project_id WHERE id = ? AND storage_path IS NULL
            """, (row["id"],)).fetchone()
            if documents:
                with project_folder(db, row["id"], *documents):
                    db.commit()
