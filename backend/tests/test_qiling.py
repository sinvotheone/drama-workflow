import json
import shutil
import time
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

PLUGIN = Path(__file__).resolve().parents[2] / "examples/video-plugins/qiling-seedance"
CAP = dict(modes=["参考生视频"], durations=[5, 10], resolutions=["720p"], aspect_ratios=["16:9"],
           max_images=2, max_total_references=2, prompt_max_chars=50, upload="qiling_image")
CHANNELS = "/api/settings/channels"
VIDEOS = "/api/projects/1/videos"


class QilingTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        db = root / "studio.sqlite3"
        self.app = create_app(db)
        self.client = self.enterContext(TestClient(self.app))
        shutil.copytree(PLUGIN, root / "plugins/video/qiling-seedance")
        info = self.client.post(CHANNELS + "/plugins/scan").json()["plugins"][0]
        self.switch = CHANNELS + "/plugins/" + info["id"]
        self.fingerprint = info["fingerprint"]
        self.enable(True)
        card = dict(name="a.md", content="## 场景\n### SC-01 教室\n- 场景生成提示词：空景\n- 正面构图提示：平视")
        story = dict(name="b.md", content="".join(f"## 区块{i}（5秒）\n场景：教室·内景·日。\n" for i in (1, 2)))
        project = self.client.post("/api/projects", json=dict(title="测试", asset=card, storyboard=story)).raise_for_status().json()
        self.folder = Path(project["storage_path"])
        Image.new("RGB", (16, 16)).save(self.folder / "images/a.png")
        with connect(db) as conn, conn:
            conn.execute("UPDATE assets SET image_path='images/a.png' WHERE id=1")
        channel = self.client.post(CHANNELS, json=dict(
            name="器灵", kind="video", base_url="https://gateway.example/v1", protocol_id=info["id"],
            models=["hosted", "tos", "cb"], api_key="demo")).raise_for_status().json()
        self.item = dict(position=0, model="hosted", duration=5, aspect_ratio="16:9", resolution="720p",
                         channel_id=channel["id"], prompt="@图片1 教室", images=[dict(id=1, image_path="images/a.png")])
        self.calls = []
        self.download = "https://8.8.8.8/movie?signature=keep"
        self.code = 200
        self.enterContext(patch.object(httpx.HTTPTransport, "handle_request", side_effect=self.reply))

    def enable(self, enabled):
        self.client.put(self.switch, json=dict(enabled=enabled, fingerprint=self.fingerprint)).raise_for_status()

    def reply(self, request):
        request.read()
        self.calls.append(request)
        path = request.url.path
        if path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": m} for m in ("hosted", "tos", "cb", "unlisted")]})
        if path == "/api/unified-capabilities":
            return httpx.Response(200, json={"video": dict(hosted=CAP, denied=CAP,
                tos=dict(CAP, upload="https"), cb=dict(CAP, upload="cb_r2", resolutions=[]))})
        if path == "/qiling-reference-upload":
            return httpx.Response(200, json={"data": {"url": "https://cdn.example/image"}})
        if path == "/v1/videos":
            return httpx.Response(200, json={"id": "task1"})
        if path == "/v1/videos/task1":
            return httpx.Response(200, json=dict(status="completed", video_url=self.download))
        if path in ("/movie", "/v1/videos/task1/content"):
            return httpx.Response(self.code, content=bytes(4) + b"ftypisom" + bytes(16))
        raise AssertionError(path)

    def wait(self, state, count=1):
        for _ in range(200):
            rows = self.client.get(VIDEOS + "/progress").json()
            if len(rows) == count and all(row["status"] == state for row in rows):
                return
            time.sleep(.05)
        self.fail(str(rows))

    def calls_for(self, path):
        return [r for r in self.calls if r.url.path == path]

    def test_style_counts_against_limit_before_upload(self):
        self.client.put("/api/settings/video-styles/active", json={"id": 1}).raise_for_status()
        response = self.client.post(VIDEOS, json=self.item)
        self.assertEqual(response.status_code, 422)
        self.assertIn("提示词超长", response.json()["detail"])
        self.assertFalse(any(r.method == "POST" for r in self.calls))

    def test_audio_batch_and_limits(self):
        voice = add_voice(self.client, "苏晚", (0, 1))
        items = [dict(self.item, position=i, audios=[voice], prompt="正文") for i in (0, 1)]
        self.assertEqual(self.client.post(VIDEOS + "/batch", json={"items": items}).status_code, 422)
        self.client.put("/api/settings/runtime", json=dict(tos_bucket="test", access_key="ak", secret_key="sk")).raise_for_status()
        with patch.dict(CAP, max_audios=1), patch.object(self.app.state.uploaders, "upload", return_value=UploadResult("https://tos/a")):
            self.client.post(VIDEOS + "/batch", json={"items": items}).raise_for_status()
            self.wait("completed", 2)
        for request in self.calls_for("/v1/videos"):
            body = json.loads(request.content)
            self.assertEqual(body["audios"], ["https://tos/a"])
            self.assertEqual(body["prompt"], "@音频1 对应苏晚的声音\n\n正文")

    def test_batch(self):
        models = self.client.post(CHANNELS + "/video-models?protocol_id=qiling-seedance",
                                  json={"channel_id": self.item["channel_id"]}).raise_for_status().json()
        self.assertEqual([m["id"] for m in models], ["hosted", "tos", "cb"])
        self.client.post(VIDEOS + "/batch", json={"items": [self.item, dict(self.item, position=1)]}).raise_for_status()
        self.wait("completed", 2)
        self.assertEqual(len(self.calls_for("/qiling-reference-upload")), 1)
        self.assertEqual(len(self.calls_for("/v1/videos")), 2)
        for req in self.calls:
            versioned = req.url.path in ("/v1/videos", "/v1/videos/task1")
            self.assertEqual(req.headers.get("X-Qiling-API-Version"), "1" if versioned else None)
            private = versioned or req.url.path in ("/v1/models", "/qiling-reference-upload")
            self.assertEqual(req.headers.get("Authorization"), "Bearer demo" if private else None)
        self.assertEqual(self.calls_for("/movie")[0].url.query, b"signature=keep")
        payload = json.loads(self.calls_for("/v1/videos")[0].content)
        self.assertEqual(payload["images"], ["https://cdn.example/image"])
        self.assertEqual(payload["seconds"], 5)
        self.assertNotIn("duration", payload)

    def test_preflight_and_tos(self):
        item = dict(self.item, model="tos")
        failure = self.client.post(VIDEOS, json=item)
        self.assertEqual(failure.status_code, 422)
        self.assertIn("TOS", failure.json()["detail"])
        self.assertFalse(any(r.method == "POST" for r in self.calls))
        self.client.put("/api/settings/runtime", json=dict(tos_bucket="test", access_key="ak", secret_key="sk")).raise_for_status()
        with patch.object(self.app.state.uploaders, "upload", return_value=UploadResult("https://test/i")) as upload:
            self.client.post(VIDEOS, json=item).raise_for_status()
            self.wait("completed")
            self.assertEqual(upload.call_args.args[0], "tos")
        self.assertFalse(self.calls_for("/qiling-reference-upload"))

    def test_resume(self):
        self.download = "/v1/videos/task1/content"
        self.code = 503
        self.client.post(VIDEOS, json=dict(self.item, model="cb", resolution="auto")).raise_for_status()
        self.wait("paused")
        self.enable(False)
        self.assertEqual(self.client.post(VIDEOS + "/1/resume").status_code, 422)
        self.enable(True)
        self.code = 200
        self.client.post(VIDEOS + "/1/resume").raise_for_status()
        self.wait("completed")
        self.assertEqual(len(self.calls_for("/v1/videos")), 1)
        self.assertNotIn("resolution", json.loads(self.calls_for("/v1/videos")[0].content))
        self.assertEqual(self.calls_for(self.download)[-1].headers["Authorization"], "Bearer demo")
