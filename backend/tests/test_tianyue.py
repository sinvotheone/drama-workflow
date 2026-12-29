import asyncio
import json
import time
from threading import Event
from types import SimpleNamespace
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from backend.db.database import connect
from backend.main import create_app
from backend.tests.test_voices import add_voice
from backend.uploaders import UploadResult
from backend.services.video_tasks import schedule
from backend.plugins.tianyue import CATALOG, UPLOAD, parse_catalog

CAT = dict(mode=[{"value": "参考图模式"}], duration=[{"value": "30"}, "5"], ratio=["16:9"],
           models=[{"value": "w", "label": "演示"}], resolution=[])
MP4 = b"\x00\x00\x00\x18ftypisom" + bytes(12)


class TianyueTests(unittest.TestCase):
    url = "/api/projects/1/videos"

    def setUp(self):
        self.db = Path(self.enterContext(TemporaryDirectory())) / "studio.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.db)))
        card = dict(name="a.md", content="## 场景\n### SC-01 教室\n- 场景生成提示词：空景\n- 正面构图提示：平视")
        story = dict(name="b.md", content="## 区块1（30秒）\n【镜头1】\n场景：教室·内景·日。")
        project = self.client.post("/api/projects", json=dict(title="测试", asset=card, storyboard=story)).raise_for_status().json()
        self.folder = Path(project["storage_path"])
        (self.folder / "images/scenes").mkdir()
        Image.new("RGB", (16, 16)).save(self.folder / "images/scenes/a.png")
        with connect(self.db) as db, db:
            db.execute("UPDATE assets SET image_path='images/scenes/a.png' WHERE id=1")
        channel = self.client.post("/api/settings/channels", json=dict(
            name="天悦", kind="video", base_url="https://gateway.example/v1", protocol_id="tianyue",
            models=["w"], api_key="secret")).json()
        self.payload = dict(position=0, model="w", duration=30, aspect_ratio="16:9", resolution="auto",
                            channel_id=channel["id"], prompt="@图片1 教室", images=[dict(id=1, image_path="images/scenes/a.png")])
        self.calls = []
        self.result = {"data": {"status": "success"}}
        self.download_status = 200
        self.enterContext(patch.object(httpx.HTTPTransport, "handle_request", side_effect=self.reply))

    def reply(self, request):
        request.read()
        self.calls.append(request)
        if str(request.url) == CATALOG:
            return httpx.Response(200, json=CAT)
        if str(request.url) == UPLOAD:
            return httpx.Response(200, json={"data": {"download_url": "https://cdn.example/i"}})
        if request.url.path == "/v1/videos":
            return httpx.Response(201, json={"task_id": "abc"})
        if request.url.path == "/v1/videos/abc":
            return httpx.Response(200, json=self.result)
        if request.url.path in ("/v1/videos/abc/content", "/movie"):
            return httpx.Response(self.download_status, content=MP4)
        raise AssertionError(request.url)

    def wait(self, state):
        for _ in range(150):
            row = self.client.get(self.url + "?position=0").json()[0]
            if row["status"] == state:
                return row
            time.sleep(0.02)
        self.fail(str(row))

    def test_active_style_first_and_saved_snapshot(self):
        url = "/api/settings/video-styles"
        self.client.put(url + "/active", json={"id": 1}).raise_for_status()
        style = self.client.get(url + "/active").json()["prompt"]
        self.client.post(self.url, json=self.payload).raise_for_status()
        self.wait("completed")
        expected = style + "\n\n" + self.payload["prompt"]
        self.assertEqual(json.loads(self.calls[2].content)["prompt"], expected)
        with connect(self.db) as db:
            snapshot = json.loads(db.execute("SELECT snapshot FROM video_tasks").fetchone()[0])
            self.assertEqual(snapshot["prompt"], expected)

    def test_batch_style(self):
        self.set_blocks(2)
        url = "/api/settings/video-styles"
        self.client.post(url, json=dict(name="清晨", prompt="柔光")).raise_for_status()
        self.client.put(url + "/active", json={"id": 2}).raise_for_status()
        self.batch([0, 1], 2).raise_for_status()
        for _ in range(200):
            if all(row["status"] == "completed" for row in self.client.get(self.url + "/progress").json()):
                break
            time.sleep(.03)
        prompts = [json.loads(c.content)["prompt"] for c in self.calls if c.url.path == "/v1/videos"]
        self.assertEqual(prompts, ["柔光\n\n" + self.payload["prompt"]] * 2)

    def test_voice_order_and_stale_selection(self):
        a = add_voice(self.client, "苏晚")
        b = add_voice(self.client, "姜棠")
        self.client.put("/api/settings/runtime", json=dict(tos_bucket="test", access_key="ak", secret_key="sk")).raise_for_status()
        item = dict(self.payload, audios=[b, a], image_mapping="@图片1 教室", prompt="对白")
        self.assertEqual(self.client.post(self.url, json=dict(item, audios=[dict(a, audio_path="bad")])).status_code, 409)
        with patch("backend.uploaders.UploadManager.upload", side_effect=lambda provider, path: UploadResult("https://tos/" + path.name)):
            self.client.post(self.url, json=item).raise_for_status()
            self.wait("completed")
        body = json.loads(self.calls[2].content)
        self.assertEqual(body["audio_urls"], ["https://tos/" + Path(v["audio_path"]).name for v in (b, a)])
        self.assertEqual(body["prompt"], "@图片1 教室\n@音频1 对应姜棠的声音\n@音频2 对应苏晚的声音\n\n对白")

    def test_video_selection_and_history(self):
        self.client.post(self.url, json=self.payload).raise_for_status()
        self.wait("completed")
        self.client.post(self.url, json=self.payload).raise_for_status()
        self.wait("completed")
        summary = self.client.get(self.url + "/progress").json()[0]
        self.assertEqual((summary["selected_id"], summary["versions"]), (1, 2))
        self.assertEqual(self.client.put("/api/projects/2/videos/2/select").status_code, 404)
        self.client.put(self.url + "/2/select").raise_for_status()
        self.client.post(self.url, json=self.payload).raise_for_status()
        self.wait("completed")
        with TestClient(create_app(self.db)) as other:
            history = other.get(self.url + "?position=0").json()
            self.assertEqual([t["id"] for t in history if t["selected"]], [2])
            self.assertEqual(other.get(self.url + "/progress").json()[0]["versions"], 3)
            self.assertEqual(other.get(self.url + "/2/file", headers={"Range":"bytes=0-7"}).content, MP4[:8])
            with connect(self.db) as db:
                path = db.execute("SELECT video_path FROM video_tasks WHERE id=1").fetchone()[0]
            (self.folder / path).unlink()
            self.assertEqual(other.put(self.url + "/1/select").status_code, 404)
            self.assertEqual(other.get(self.url + "/progress").json()[0]["selected_id"], 2)
            self.assertEqual(other.get(self.url + "/1/thumbnail").status_code, 404)
            import av
            path = self.folder / "videos/分镜001_2.mp4"
            path.unlink()
            with av.open(str(path), "w") as movie:
                stream = movie.add_stream("mpeg4", rate=25)
                stream.width, stream.height, stream.pix_fmt = 320, 180, "yuv420p"
                frame = av.VideoFrame.from_image(Image.new("RGB", (320, 180), "blue"))
                for packet in stream.encode(frame) + stream.encode():
                    movie.mux(packet)
            response = other.get(self.url + "/2/thumbnail").raise_for_status()
            from io import BytesIO
            with Image.open(BytesIO(response.content)) as cover:
                self.assertEqual(cover.size, (192, 108))

    def test_upload_submit_download(self):
        self.client.post(self.url, json=self.payload).raise_for_status()
        task = self.wait("completed")
        self.assertEqual(task["remote_id"], "abc")
        self.assertEqual(self.client.get(self.url + "/1/file").content, MP4)
        self.assertEqual(self.client.get("/api/projects/2/videos/1/file").status_code, 404)
        self.assertEqual([r.headers.get("authorization") for r in self.calls], [None, None] + ["Bearer secret"] * 3)
        self.assertIn(b"image/jpeg", self.calls[1].content)
        self.assertEqual(json.loads(self.calls[2].content), dict(
            model="w", duration=30, video_duration=30, aspect_ratio="16:9", mode="参考图模式",
            prompt=self.payload["prompt"], image_urls=["https://cdn.example/i"]))

    def test_resume_without_resubmit_and_external_download(self):
        self.download_status = 503
        self.client.post(self.url, json=self.payload).raise_for_status()
        self.wait("paused")
        self.download_status = 200
        self.result = dict(status="completed", result_url="https://8.8.8.8/movie")
        self.client.post(self.url + "/1/resume").raise_for_status()
        self.wait("completed")
        self.assertEqual(sum(r.method == "POST" for r in self.calls), 2)
        self.assertEqual(self.calls[-1].url.path, "/movie")
        self.assertNotIn("authorization", self.calls[-1].headers)

    def test_invalid_or_busy(self):
        for values, status in ((dict(duration=2), 422), (dict(images=[]), 422),
                               (dict(images=[dict(id=99, image_path="images/a.png")]), 409)):
            self.assertEqual(self.client.post(self.url, json=self.payload | values).status_code, status)
        self.assertFalse(any(r.method == "POST" for r in self.calls))
        self.result = dict(status="queued")
        self.client.post(self.url, json=self.payload).raise_for_status()
        self.wait("running")
        self.assertEqual(self.client.post(self.url, json=self.payload).status_code, 409)

    def set_blocks(self, count, extra=""):
        story = "".join(f"## 区块{i+1}（30秒）\n场景：教室·内景·日。\n" for i in range(count))
        with connect(self.db) as db, db:
            db.execute("UPDATE project_documents SET storyboard_content=?", (story + extra,))

    def batch(self, positions, concurrency):
        items = [self.payload | dict(position=i) for i in positions]
        return self.client.post(self.url + "/batch", json=dict(items=items, concurrency=concurrency))

    def test_review_blocks_whole_batch(self):
        self.set_blocks(2, "人物：小林")
        result = self.batch([0, 1], 3)
        self.assertEqual(result.status_code, 422)
        self.assertIn("区块2：小林", result.json()["detail"])
        self.assertEqual(self.client.get(self.url + "/progress").json(), [])
        for invalid in (0, 129, 1.5, True):
            self.assertEqual(self.batch([0], invalid).status_code, 422)
        self.assertEqual(self.batch([0, 0], 1).status_code, 422)
        self.assertFalse(self.calls)
        self.client.put("/api/projects/1/storyboard/1/reference",
                        json=dict(kind="character", label="小林", ids=[])).raise_for_status()
        with patch("backend.api.videos.schedule") as schedule:
            self.assertEqual(self.batch([0, 1], 128).status_code, 202)
            schedule.assert_awaited_once()
            self.assertEqual(self.batch([0], 1).status_code, 409)

    def test_task_centre_video_actions(self):
        self.set_blocks(2)
        self.client.put("/api/settings/video-styles/active", json={"id": 1}).raise_for_status()
        with patch("backend.api.videos.schedule") as mocked:
            self.batch([0, 1], 1).raise_for_status()
            args = mocked.call_args.args
        self.client.post("/api/tasks/video/2/cancel").raise_for_status()
        self.result = dict(status="failed", error="模拟失败")
        self.client.portal.call(schedule, *args)
        self.wait("failed")
        original = self.client.get("/api/tasks/video/1").json()["snapshot"]["prompt"]
        self.assertTrue(original.startswith("超写实"))
        self.result = dict(status="completed")
        self.download_status = 503
        self.client.post("/api/tasks/video/1/retry").raise_for_status()
        self.wait("paused")
        self.assertEqual(self.client.post("/api/tasks/video/3/retry").status_code, 409)
        self.download_status = 200
        self.client.post("/api/tasks/video/3/resume").raise_for_status()
        self.wait("completed")
        self.assertEqual(self.client.get("/api/tasks/video/3/file").content, MP4)
        self.assertEqual(self.client.get("/api/tasks?kind=video").json()["counts"],
                         dict(failed=1, completed=1, cancelled=1))
        prompts = [json.loads(call.content)["prompt"] for call in self.calls if call.url.path == "/v1/videos"]
        self.assertEqual(prompts, [original, original])

    def test_limit_and_queued_progress(self):
        self.set_blocks(4)
        started, release = Event(), Event()
        def block(plugin, task_id):
            from backend.plugins import TaskResult
            started.set()
            release.wait(timeout=8)
            return TaskResult(task_id=task_id, status="failed", error="模拟失败")
        def statuses():
            return [r["status"] for r in self.client.get(self.url + "/progress").json()]
        with patch("backend.plugins.tianyue.Tianyue.query", block):
            try:
                self.batch([0, 1, 2], 1).raise_for_status()
                self.assertTrue(started.wait(5))
                self.assertEqual(self.batch([3, 2], 1).status_code, 409)
                self.assertCountEqual(statuses(), ["running", "queued", "queued"])
                self.batch([3], 1).raise_for_status()
                self.assertCountEqual(statuses(), ["running", "queued", "queued", "queued"])
            finally:
                release.set()
            for _ in range(200):
                if statuses().count("failed") == 4:
                    break
                time.sleep(0.05)
            self.assertEqual(statuses().count("failed"), 4)

    def test_failure_and_grouped_catalog(self):
        groups = dict(group=["w", "extra"])
        self.assertEqual(len(parse_catalog(CAT | dict(models_group=groups))), 2)
        self.result = dict(status="failed", error={"message": "invalid"})
        self.client.post(self.url, json=self.payload).raise_for_status()
        self.assertEqual(self.wait("failed")["error"], "invalid")


class VideoQueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_128_slots_shared_across_batches(self):
        app = SimpleNamespace(state=SimpleNamespace(video_queues={}, video_jobs=set(), database=None, video_pool=None, stages=None))
        running = set()
        full = asyncio.Event()
        finish = asyncio.Event()

        async def simulate(database, task, pool, stages):
            running.add(task)
            if len(running) == 128:
                full.set()
            await finish.wait()
            running.remove(task)

        with patch("backend.services.video_tasks.run_video", simulate):
            await schedule(app, 1, [(i,) for i in range(100)], 128)
            await schedule(app, 1, [(i,) for i in range(100, 130)], 128)
            await asyncio.wait_for(full.wait(), timeout=3)
            self.assertEqual(len(running), 128)
            self.assertEqual(len(app.state.video_jobs), 130)
            finish.set()
            await asyncio.gather(*app.state.video_jobs)
            self.assertEqual(app.state.video_queues[1].active, 0)
