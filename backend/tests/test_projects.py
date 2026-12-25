import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.db.database import connect, initialize_database
from backend.main import create_app


class ProjectTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db = Path(directory) / "studio.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.db)))

    def test_document_project_keeps_both_originals_and_lists_only_metadata(self):
        card = dict(name="资产卡.md", content="## 场景\r\n### SC-01 教室\r\n")
        shots = dict(name="分镜提示词.md", content="## 区块1\n【镜头1】\n")
        payload = dict(title="  新剧  ", asset=card, storyboard=shots)
        for bad in ({"title": " "}, {"asset": None}, {"storyboard": shots | {"content": "\n"}}):
            self.assertEqual(self.client.post("/api/projects", json=payload | bad).status_code, 422)
        response = self.client.post("/api/projects", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        summary = response.json()
        self.assertEqual(summary["title"], "新剧")
        self.assertEqual((summary["asset_name"], summary["storyboard_name"]), (card["name"], shots["name"]))
        with TestClient(create_app(self.db)) as reopened:
            listing = reopened.get("/api/projects").json()
            self.assertEqual(len(listing), 1)
            self.assertEqual(listing[0], summary)
            self.assertNotIn("asset_content", listing[0])
            self.assertNotIn("storyboard_content", listing[0])
            detail = reopened.get(f"/api/projects/{summary['id']}").json()
            self.assertEqual(detail["asset_content"], card["content"])
            self.assertEqual(detail["storyboard_content"], shots["content"])

    def test_media_channels(self):
        url = "/api/settings/channels"
        for kind in ("image", "video", "text"):
            response = self.client.post(url, json=dict(name=kind, kind=kind, base_url="https://example.org"))
            self.assertEqual(response.status_code, 422 if kind == "text" else 201)
        self.assertEqual([item["kind"] for item in self.client.get(url).json()], ["image", "video"])


class MigrationTests(unittest.TestCase):
    def test_upgrade_preserves_documents_and_channels(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "old.sqlite3"
            with connect(path) as db:
                db.executescript("""
                    PRAGMA user_version = 6;
                    CREATE TABLE projects (id INTEGER PRIMARY KEY, title TEXT, created_at TEXT, chapter_count INTEGER);
                    CREATE TABLE project_documents (project_id INTEGER PRIMARY KEY REFERENCES projects(id),
                        asset_name TEXT, asset_content TEXT, storyboard_name TEXT, storyboard_content TEXT);
                    CREATE TABLE project_chapters (project_id INTEGER REFERENCES projects(id));
                    CREATE TABLE model_channels (id INTEGER PRIMARY KEY, name TEXT, kind TEXT, base_url TEXT, api_key TEXT);
                    INSERT INTO projects VALUES (8, '原项目', '2026-01-01', 0);
                    INSERT INTO project_documents VALUES (8, 'a.md', '场景', 'b.md', '镜头');
                    INSERT INTO model_channels VALUES (4, '图片', 'image', 'https://example.org', '');
                """)
            initialize_database(path)
            with TestClient(create_app(path)) as client:
                self.assertEqual(client.get("/api/projects/8").json()["storyboard_content"], "镜头")
                self.assertEqual(client.get("/api/settings/channels").json()[0]["id"], 4)
            with connect(path) as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
                self.assertEqual(tables - {"sqlite_sequence"}, {
                    "projects", "project_documents", "model_channels", "model_channel_models",
                })
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
