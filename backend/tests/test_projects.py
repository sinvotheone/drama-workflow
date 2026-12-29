import sqlite3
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

    def test_rename_and_delete_preserve_local_files(self):
        card = dict(name="a.md", content="## 道具\n### PR-01 书\n- 道具生成提示词：书")
        payload = dict(title="项目", asset=card, storyboard=dict(name="b.md", content="## 区块1\n开场"))
        project = self.client.post("/api/projects", json=payload).raise_for_status().json()
        other = self.client.post("/api/projects", json=payload).raise_for_status().json()
        url = f"/api/projects/{project['id']}"
        self.assertEqual(self.client.patch(url, json={"title": " "}).status_code, 422)
        renamed = self.client.patch(url, json={"title": "  新项目  "}).raise_for_status().json()
        self.assertEqual(renamed["title"], "新项目")
        self.assertEqual(renamed["storage_path"], project["storage_path"])
        self.assertEqual(self.client.get(url + "/storyboard").json()["title"], "新项目")
        with connect(self.db) as db, db:
            db.execute("UPDATE assets SET status='queued' WHERE project_id=?", (project["id"],))
        self.assertEqual(self.client.delete(url).status_code, 409)
        with connect(self.db) as db, db:
            db.execute("UPDATE assets SET status='pending' WHERE project_id=?", (project["id"],))
            db.execute("""INSERT INTO video_tasks(project_id,position,channel_id,protocol_id,base_url,model,snapshot,status)
                          VALUES(?,0,1,'test','https://example.org','test','{}','running')""", (project["id"],))
        self.assertEqual(self.client.delete(url).status_code, 409)
        with connect(self.db) as db, db:
            db.execute("UPDATE video_tasks SET status='completed' WHERE project_id=?", (project["id"],))
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, json={"title": "项目"}).status_code, 404)
        self.assertEqual(self.client.get("/api/projects").json(), [other])
        with connect(self.db) as db:
            self.assertFalse(db.execute("SELECT 1 FROM assets WHERE project_id=?", (project["id"],)).fetchone())
            self.assertFalse(db.execute("SELECT 1 FROM video_tasks WHERE project_id=?", (project["id"],)).fetchone())
        self.assertTrue((Path(project["storage_path"]) / "documents/assets.md").is_file())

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

    def test_preview_counts_identities_separately_and_does_not_create_project(self):
        card = dict(name="资产卡.md", content="""## 一 场景
### SC-01 教室
- 场景生成提示词（全部视角共用）：空景
- 正面构图提示：平视
- 反打构图提示：反打
## 二 道具
### PR-01 书
- 道具生成提示词：旧书
## 三 角色
### CH-01 小林
#### CH-01-V01 小林｜常态
- 完整生图提示词：夏装
#### CH-01-V02 小林｜冬衣
- 完整生图提示词：冬装
## 四 群像
### 群像01「学员」
""")
        url = "/api/projects/asset-preview"
        response = self.client.post(url, json=card)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["counts"], {"scene": 1, "prop": 1, "character": 2})
        self.assertEqual(result["character_count"], 1)
        self.assertEqual([a["prompt"] for a in result["assets"]], ["空景\n平视", "旧书", "夏装", "冬装"])
        self.assertEqual(result["assets"][0]["prompt_lines"], [3, 4])
        card["content"] = card["content"].replace("正面构图提示", "其他")
        invalid = self.client.post(url, json=card)
        self.assertEqual(invalid.status_code, 422)
        self.assertIn("SC-01", invalid.json()["detail"])
        self.assertEqual(self.client.get("/api/projects").json(), [])

    def test_video_styles(self):
        url = "/api/settings/video-styles"
        self.assertIsNone(self.client.get(url + "/active").json())
        preset, = self.client.get(url).json()
        self.assertEqual(preset["name"], "仿真人")
        self.assertTrue(preset["prompt"].startswith("超写实环境摄影"))
        self.assertTrue(preset["prompt"].endswith("非3D渲染。"))
        for data in [dict(name=" ", prompt="a"), dict(name="x", prompt=" ")]:
            self.assertEqual(self.client.post(url, json=data).status_code, 422)
        data = dict(name="夜景", prompt="夜色")
        self.client.post(url, json=data).raise_for_status()
        self.assertEqual(self.client.post(url, json=data).status_code, 409)
        for i in (1, 2):
            rows = self.client.put(url + "/active", json={"id": i}).json()
            self.assertEqual([r["id"] for r in rows if r["active"]], [i])
        self.assertEqual(self.client.put(url + "/active", json={"id": 999}).status_code, 404)
        self.client.put(url + "/2", json=dict(name="月夜", prompt="月色")).raise_for_status()
        with TestClient(create_app(self.db)) as client:
            self.assertEqual(client.get(url + "/active").json()["prompt"], "月色")
            client.delete(url + "/2").raise_for_status()
            self.assertIsNone(client.get(url + "/active").json())
            client.put(url + "/active", json={"id": 1}).raise_for_status()
            client.put(url + "/active", json={"id": None}).raise_for_status()
            self.assertIsNone(client.get(url + "/active").json())

    def test_project_libraries_are_isolated_and_survive_reopen(self):
        url = "/api/projects"
        for title in ("旧书", "新书"):
            card = dict(name="道具.md", content=f"## 道具\n### PR-01 书\n- 道具生成提示词：{title}")
            result = self.client.post(url, json=dict(title=title, asset=card, storyboard=card))
            project_id = result.json()["id"]
            library = self.client.get(f"{url}/{project_id}/assets").json()
            self.assertEqual(library["assets"][0]["prompt"], title)
        with TestClient(create_app(self.db)) as client:
            first = client.get(url + "/1/assets").json()
            self.assertEqual(first["title"], "旧书")
            self.assertEqual(first["assets"][0]["prompt"], "旧书")
            self.assertEqual(client.get(url + "/99/assets").status_code, 404)

    def test_assets_are_written_on_creation_and_owned_by_project(self):
        card = dict(name="物品.md", content="## 道具\n### PR-01 书\n- 道具生成提示词：旧书")
        for title in ("甲", "乙"):
            response = self.client.post("/api/projects", json=dict(title=title, asset=card, storyboard=card))
            self.assertEqual(response.status_code, 201)
        with connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM assets").fetchone()[0], 2)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE assets SET project_id = 1, position = 1 WHERE project_id = 2")
            db.execute("DELETE FROM projects WHERE id = 1")
            db.execute("UPDATE assets SET prompt = '新书' WHERE project_id = 2")
            self.assertEqual(db.execute("SELECT count(*) FROM assets").fetchone()[0], 1)
            db.commit()
        item = self.client.get("/api/projects/2/assets").json()["assets"][0]
        self.assertEqual((item["prompt"], item["status"], item["image_path"]), ("新书", "pending", None))
        self.assertGreater(item["id"], 0)

    def test_storage_settings_apply_only_to_future_projects(self):
        url = "/api/settings/storage"
        root = self.db.parent
        payload = dict(title="项目", asset=dict(name="a.txt", content="原文\r\n第二行"),
                       storyboard=dict(name="s.md", content="分镜"))
        first = self.client.post("/api/projects", json=payload).json()
        self.assertEqual(Path(first["storage_path"]), root / "projects/项目")
        custom = root / "素材 目录"
        (custom / "项目").mkdir(parents=True)
        (custom / "项目/keep").write_text("existing")
        self.assertEqual(self.client.put(url, json={"projects_dir": str(custom)}).status_code, 200)
        with TestClient(create_app(self.db)) as client:
            self.assertEqual(Path(client.get(url).json()["projects_dir"]), custom.resolve())
            second = client.post("/api/projects", json=payload).json()
            folder = Path(second["storage_path"])
            self.assertEqual(folder, custom.resolve() / "项目 (2)")
            self.assertEqual((custom / "项目/keep").read_text(), "existing")
            self.assertEqual({f.name for f in folder.iterdir()}, {"documents", "images", "videos", "exports"})
            self.assertEqual((folder / "documents/assets.md").read_bytes(), payload["asset"]["content"].encode())
            self.assertEqual(client.put(url, json={"projects_dir": None}).status_code, 200)
            self.assertEqual(client.get("/api/projects").json(), [second, first])
            self.assertEqual(Path(client.get(url).json()["projects_dir"]), root / "projects")

    def test_unsafe_titles_are_sanitized_without_changing_project_title(self):
        doc = dict(name="test.md", content="素材")
        for title, name in (("剧名:上/下", "剧名_上_下"), ("NUL.txt", "_NUL.txt"), ("..", "项目")):
            project = self.client.post("/api/projects", json=dict(title=title, asset=doc, storyboard=doc))
            data = project.raise_for_status().json()
            self.assertEqual(data["title"], title)
            self.assertEqual(Path(data["storage_path"]).name, name)

    def test_missing_directory_does_not_leave_a_partial_project(self):
        url = "/api/settings/storage"
        for invalid in ("relative", str(self.db)):
            self.assertEqual(self.client.put(url, json={"projects_dir": invalid}).status_code, 422)
        custom = self.db.parent / "temporary"
        custom.mkdir()
        self.client.put(url, json={"projects_dir": str(custom)})
        custom.rmdir()
        doc = dict(name="test.md", content="素材")
        result = self.client.post("/api/projects", json=dict(title="项目", asset=doc, storyboard=doc))
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.client.get("/api/projects").json(), [])

    def test_media_channels(self):
        url = "/api/settings/channels"
        for kind in ("image", "video", "text"):
            response = self.client.post(url, json=dict(name=kind, kind=kind, base_url="https://example.org"))
            self.assertEqual(response.status_code, 422 if kind == "text" else 201)
        self.assertEqual([item["kind"] for item in self.client.get(url).json()], ["image", "video"])


class MigrationTests(unittest.TestCase):
    def test_v10_migrates_cached_and_uncached_assets_once(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "studio.sqlite3"
            initialize_database(path)
            card = """## 角色
### CH-01 小林
#### CH-01-V02 小林｜冬衣
- 完整生图提示词：冬装
#### CH-01-V01 小林｜夏衣
- 完整生图提示词：夏装"""
            with TestClient(create_app(path)) as client:
                cached = client.post("/api/projects/asset-preview", json=dict(name="a.md", content=card)).text
            with connect(path) as db:
                db.executescript("""
                    DROP TABLE asset_references; ALTER TABLE model_channels DROP COLUMN max_reference_images; DROP TABLE jianying_settings; DROP TABLE image_tasks; DROP TABLE video_styles; DROP TABLE storyboard_prompts; DROP TABLE runtime_settings; DROP TABLE upload_cache; DROP TABLE video_tasks; DROP TABLE storyboard_choices;
                    DROP TABLE asset_images;
                    DROP TABLE assets;
                    ALTER TABLE project_documents DROP COLUMN asset_error;
                    ALTER TABLE project_documents ADD COLUMN assets_json TEXT;
                    PRAGMA user_version = 10;
                    INSERT INTO projects (id, title) VALUES (1, '甲'), (2, '乙');
                """)
                db.executemany("INSERT INTO project_documents VALUES (?, 'a.md', ?, 'b.md', '分镜', ?)",
                               [(1, "旧格式", cached), (2, card, None)])
                db.commit()
            initialize_database(path)
            with TestClient(create_app(path)) as client:
                for project_id in (1, 2):
                    library = client.get(f"/api/projects/{project_id}/assets").json()
                    self.assertEqual(library["character_count"], 1)
                    self.assertEqual(library["counts"]["character"], 2)
                    self.assertEqual([a["prompt"] for a in library["assets"]], ["冬装", "夏装"])
                    self.assertEqual(library["assets"][0]["prompt_lines"], [4])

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
                self.assertEqual((path.parent / "projects/原项目/documents/storyboard.md").read_text(encoding="utf8"), "镜头")
                channel = client.get("/api/settings/channels").json()[0]
                self.assertEqual((channel["id"], channel["protocol_id"]), (4, "gpt_image_json"))
            with connect(path) as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
                self.assertEqual(tables - {"sqlite_sequence"}, {
                    "projects", "project_documents", "model_channels", "model_channel_models", "storage_settings", "assets", "asset_images", "storyboard_choices", "video_tasks", "runtime_settings", "upload_cache", "storyboard_prompts", "video_styles", "image_tasks", "jianying_settings", "asset_references",
                })
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
