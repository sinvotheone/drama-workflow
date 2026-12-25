import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.db import migrations
from backend.db.database import connect, initialize_database
from backend.main import create_app


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "studio.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.db)))
        self.source = "第一章 开始\n甲。\n第二章 雨夜\n乙。"
        preview = self.client.post("/api/projects/preview", content=self.source.encode()).json()
        self.payload = dict(preview, title="测试", source_name="测试.txt")
        self.project = self.client.post("/api/projects", json=self.payload).json()
        self.base = f"/api/projects/{self.project['id']}"
        self.workflow = self.base + "/workflow"
        self.draft = self.workflow + "/chapters/0"

    def test_resume_does_not_imply_completion(self):
        self.assertEqual(self.project["current_step"], "novel_split")
        other = self.client.post("/api/projects", json=self.payload).json()
        for step in ("novel_split", "script_rewrite", "assets", "storyboard", "video"):
            cursor = dict(current_step=step, current_chapter=1, layout_version=1)
            self.assertEqual(self.client.put(self.workflow + "/position", json=cursor).status_code, 204)
            saved = self.client.get(self.base).json()
            self.assertEqual(saved["current_step"], step)
            self.assertEqual(saved["current_chapter"], 1)
            self.assertEqual(saved["chapters"][1]["revision"], 0)
        for bad, code in ((dict(current_step="unknown"), 422), (dict(current_chapter=2), 409)):
            self.assertEqual(self.client.put(self.workflow + "/position", json=cursor | bad).status_code, code)
        with TestClient(create_app(self.db)) as reopened:
            self.assertEqual(reopened.get(self.base).json()["current_step"], "video")
            self.assertEqual(reopened.get(f"/api/projects/{other['id']}").json()["current_chapter"], 0)
            self.assertNotIn("source", reopened.get("/api/projects").json()[0])

    def test_drafts_are_isolated_and_references_survive_reordering(self):
        draft = self.client.get(self.draft).json()
        draft.update(script="剧本一", assets=[
            dict(id="scene", kind="scene", name="站台", prompt="薄雾"),
            dict(id="lead", kind="character", name="沈玥", prompt="灰大衣"),
        ], shots=[dict(prompt="推镜", duration=8, asset_ids=["lead", "scene"])])
        result = self.client.put(self.draft, json=draft)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.client.put(self.draft, json=draft).status_code, 409)
        saved = result.json()
        saved["assets"].reverse()
        self.assertEqual(self.client.put(self.draft, json=saved).status_code, 200)
        self.assertEqual(self.client.get(self.draft).json()["shots"], draft["shots"])
        self.assertEqual(self.client.get(self.workflow + "/chapters/1").json()["script"], "")
        self.assertEqual(self.client.get(self.workflow + "/chapters/2").status_code, 404)
        chapter = self.client.get(self.base).json()["chapters"][0]
        self.assertEqual((chapter["has_script"], chapter["asset_count"], chapter["shot_count"]), (True, 2, 1))
        self.assertEqual(self.client.put(self.draft, json=saved | {"assets": []}).status_code, 422)
        self.assertEqual(self.client.put(self.draft, json=saved | {"assets": saved["assets"] * 2}).status_code, 422)

    def test_split_validation_and_conflicts(self):
        layout = self.base + "/chapters"
        stale = self.client.get(self.draft).json()
        merged = dict(layout_version=1, chapters=[dict(title="整章", start_line=0, end_line=4)])
        gap = dict(layout_version=1, chapters=[dict(title="漏行", start_line=1, end_line=4)])
        self.assertEqual(self.client.put(layout, json=gap).status_code, 422)
        result = self.client.put(layout, json=merged).json()
        self.assertEqual(result["chapter_count"], 1)
        self.assertEqual(result["source"], self.source)
        self.assertEqual(self.client.put(layout, json=merged).status_code, 409)
        self.assertEqual(self.client.put(self.draft, json=stale | {"script": "过期"}).status_code, 409)
        updated = self.client.get(self.draft).json() | {"script": "手写草稿"}
        self.assertEqual(self.client.put(self.draft, json=updated).status_code, 200)
        restore = dict(layout_version=2, chapters=self.payload["chapters"])
        self.assertEqual(self.client.put(layout, json=restore).status_code, 409)
        self.assertEqual(self.client.get(self.draft).json()["script"], "手写草稿")

    def test_draft_moves_with_original_lines_when_an_earlier_chapter_is_split(self):
        second = self.workflow + "/chapters/1"
        draft = self.client.get(second).json() | {"script": "第二章剧本"}
        self.assertEqual(self.client.put(second, json=draft).status_code, 200)
        chapters = [
            dict(title="前段", start_line=0, end_line=1),
            dict(title="后段", start_line=1, end_line=2),
            dict(title="第二章改名", start_line=2, end_line=4),
        ]
        layout = dict(layout_version=1, current_chapter=2, chapters=chapters)
        result = self.client.put(self.base + "/chapters", json=layout)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["current_chapter"], 2)
        self.assertEqual(self.client.get(second).json()["script"], "")
        self.assertEqual(self.client.get(self.workflow + "/chapters/2").json()["script"], "第二章剧本")
        self.assertEqual(self.client.put(second, json=draft).status_code, 409)
        with connect(self.db) as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_prompt_choices_belong_to_project_and_stage(self):
        url = "/api/settings/prompts"
        prompt = self.client.post(url, json=dict(name="测试版", stage="assets", content="提取场景")).json()
        choice = dict(prompt_id=prompt["id"])
        target = self.workflow + "/prompts/"
        self.assertEqual(self.client.put(target + "rewrite", json=choice).status_code, 404)
        self.assertEqual(self.client.put(target + "assets", json=choice).status_code, 204)
        self.assertEqual(self.client.get(self.base).json()["prompt_ids"], {"assets": prompt["id"]})
        self.client.delete(f"{url}/{prompt['id']}")
        self.assertEqual(self.client.get(self.base).json()["prompt_ids"], {})


class MigrationTests(unittest.TestCase):
    def test_existing_v4_project_and_prompt_are_preserved(self):
        with TemporaryDirectory() as root:
            database = Path(root) / "v4.sqlite3"
            with connect(database) as db, db:
                migrations._create_settings(db)
                migrations._migrate_model_channels(db)
                migrations._create_projects(db)
                migrations._separate_project_sources(db)
                db.execute("PRAGMA user_version = 4")
                db.execute("""
                    INSERT INTO projects (id, title, source_name, encoding, char_count, chapter_count)
                    VALUES (7, '旧项目', '旧.txt', 'utf-8', 2, 1)
                """)
                db.execute("INSERT INTO project_sources VALUES (7, '原文')")
                db.execute("INSERT INTO project_chapters VALUES (7, 0, '正文', 0, 1)")
                db.execute("INSERT INTO prompt_templates (name, stage, content) VALUES ('自定义', 'rewrite', '改写')")
            initialize_database(database)
            with TestClient(create_app(database)) as client:
                project = client.get("/api/projects/7").json()
                self.assertEqual((project["current_step"], project["current_chapter"]), ("novel_split", 0))
                self.assertEqual(project["source"], "原文")
                self.assertEqual(project["chapters"][0]["title"], "正文")
                self.assertEqual(client.get("/api/settings/prompts").json()[-1]["content"], "改写")
            with connect(database) as db:
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
