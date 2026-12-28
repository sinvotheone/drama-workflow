import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.db.database import connect
from backend.main import create_app
from backend.services.jianying import create_draft


class JianyingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.db = self.root / "studio.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.db)))
        self.drafts = self.root / "剪映草稿"
        self.drafts.mkdir()
        project = self.client.post("/api/projects", json={
            "title": "项目甲", "asset": {"name": "a.md", "content": "## 道具"},
            "storyboard": {"name": "b.md", "content": "## 区块1 开场\n内容\n## 区块2 会议\n内容\n## 区块3 尾声\n内容"},
        }).raise_for_status().json()
        self.project_id = project["id"]
        self.project = Path(project["storage_path"])
        self.url = f"/api/projects/{self.project_id}/jianying"
        self.settings = "/api/settings/storage"
        self.second = self.add_video(1, "会议", selected=True)
        self.add_video(0, "旧版")
        self.first = self.add_video(0, "开场", selected=True)
        self.add_video(2, "尾声", selected=True, exists=False)

    def add_video(self, position, name, *, selected=False, exists=True):
        relative = f"videos/{name}.mp4"
        if exists:
            (self.project / relative).write_bytes(b"test")
        with connect(self.db) as db, db:
            return db.execute("""
                INSERT INTO video_tasks(project_id, position, channel_id, protocol_id, base_url,
                    model, snapshot, status, video_path, selected)
                VALUES (?, ?, 1, 'test', 'https://example.org', 'test', '{}', 'completed', ?, ?)
            """, (self.project_id, position, relative, selected)).lastrowid

    def test_settings_are_persistent_and_independent(self):
        self.assertIsNone(self.client.get(self.settings).json()["jianying_drafts_dir"])
        self.assertEqual(self.client.put(self.settings + "/jianying",
                                        json={"jianying_drafts_dir": "relative"}).status_code, 422)
        custom = self.root / "projects-custom"
        custom.mkdir()
        self.client.put(self.settings, json={"projects_dir": str(custom)}).raise_for_status()
        data = self.client.put(self.settings + "/jianying",
                               json={"jianying_drafts_dir": str(self.drafts)}).raise_for_status().json()
        self.assertEqual(data["projects_dir"], str(custom))
        self.client.put(self.settings, json={"projects_dir": None}).raise_for_status()
        with TestClient(create_app(self.db)) as reopened:
            self.assertEqual(reopened.get(self.settings).json()["jianying_drafts_dir"], str(self.drafts))
        response = self.client.put(self.settings + "/jianying", json={"jianying_drafts_dir": None})
        self.assertIsNone(response.raise_for_status().json()["jianying_drafts_dir"])

    def test_preview_and_export_use_confirmed_versions_in_storyboard_order(self):
        plan = self.client.get(self.url).raise_for_status().json()
        self.assertEqual([item["task_id"] for item in plan["ready"]], [self.first, self.second])
        self.assertEqual(plan["missing"], [{"position": 2, "title": "区块3 尾声", "reason": "视频文件丢失"}])
        payload = {"directory": str(self.drafts), "task_ids": [self.first, self.second]}
        self.assertEqual(self.client.post(self.url, json=payload).status_code, 422)
        self.client.put(self.settings + "/jianying",
                        json={"jianying_drafts_dir": str(self.drafts)}).raise_for_status()
        self.assertEqual(self.client.post(self.url, json=payload).status_code, 409)
        with patch("backend.api.jianying.create_draft", return_value=self.drafts / "新草稿") as writer:
            response = self.client.post(self.url, json={**payload, "allow_partial": True})
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(response.json()["count"], 2)
            self.assertEqual(self.client.post(self.url, json={**payload, "task_ids": [self.second, self.first],
                                                              "allow_partial": True}).status_code, 409)
            writer.assert_called_once_with(self.drafts, "项目甲", [
                self.project / "videos/开场.mp4", self.project / "videos/会议.mp4",
            ])


@unittest.skipUnless(os.environ.get("DRAMA_TEST_JIANYING") and shutil.which("ffmpeg"),
                     "requires local Jianying tools and ffmpeg")
class RealDraftTest(unittest.TestCase):
    def test_generates_two_independent_drafts_with_local_media(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        directory = root / "草稿"
        directory.mkdir()
        clips = [root / "开场.mp4", root / "尾声.mp4"]
        for source, color in zip(clips, ("blue", "red")):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={color}:s=96x160:d=1",
                            "-f", "lavfi", "-i", "sine=frequency=400:duration=1",
                            "-c:v", "libx264", "-c:a", "aac", "-shortest", str(source)], check=True)
        first = create_draft(directory, "测试电视剧", clips)
        second = create_draft(directory, "测试电视剧", clips)
        self.assertNotEqual(first, second)
        for path in (first, second):
            content = next(path / name for name in ("draft_info.json", "draft_content.json")
                           if (path / name).is_file())
            draft = json.loads(content.read_text(encoding="utf-8-sig"))
            segments = next(track["segments"] for track in draft["tracks"] if track["type"] == "video")
            self.assertEqual(len(segments), 2)
            self.assertEqual([s["target_timerange"]["start"] for s in segments], [0, 1_000_000])
            self.assertEqual([s["target_timerange"]["duration"] for s in segments], [1_000_000, 1_000_000])
            self.assertEqual((draft["canvas_config"]["width"], draft["canvas_config"]["height"]), (96, 160))
            for segment, clip in zip(segments, clips):
                material = next(item for item in draft["materials"]["videos"] if item["id"] == segment["material_id"])
                copy = Path(material["path"])
                self.assertEqual(copy.parent, path / "materials")
                self.assertEqual(copy.read_bytes(), clip.read_bytes())
