import json
import unittest
from base64 import b64encode
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from backend.db.database import connect
from backend.main import create_app


class ImageTests(unittest.TestCase):
    url = "/api/projects/1/assets"

    def setUp(self):
        self.database = Path(self.enterContext(TemporaryDirectory())) / "test.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.database)))
        card = dict(name="card.md", content="""## 道具
### PR-01 书
- 道具生成提示词：书本
### PR-02 笔
- 道具生成提示词：铅笔""")
        for title in ("甲", "乙"):
            self.client.post("/api/projects", json=dict(title=title, asset=card, storyboard=card)).raise_for_status()
        channel = self.client.post("/api/settings/channels", json=dict(
            name="图", kind="image", base_url="https://example.org", models=["gpt-image-2"], api_key="test-key"
        )).json()
        self.options = dict(channel_id=channel["id"], model="gpt-image-2", asset_ids=[1], aspect_ratio="9:16")
        image = BytesIO()
        Image.new("RGB", (8, 8), "blue").save(image, "PNG")
        self.png = image.getvalue()
        self.send = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request"))
        self.success = httpx.Response(200, json={"data": [{"b64_json": b64encode(self.png).decode()}]})

    def generate(self, **changes):
        return self.client.post(self.url + "/generate", json=self.options | changes)

    def test_save_and_failed_regeneration(self):
        self.send.return_value = self.success
        self.assertEqual(self.generate(asset_ids=[1, 1]).json(), {"queued": 1})
        request = self.send.call_args.args[0]
        self.assertEqual(request.headers["Authorization"], "Bearer test-key")
        self.assertEqual(json.loads(request.content), dict(model="gpt-image-2", prompt="书本", n=1, size="1440x2560"))
        item = self.client.get(self.url).json()["assets"][0]
        self.assertEqual(item["status"], "completed")
        self.assertEqual((self.database.parent / "projects/1" / item["image_path"]).read_bytes(), self.png)
        self.send.return_value = httpx.Response(429, text="test-key")
        self.assertEqual(self.generate().status_code, 202)
        failed = self.client.get(self.url).json()["assets"][0]
        self.assertEqual(failed["status"], "failed")
        self.assertIn("429", failed["generation_error"])
        self.assertNotIn("test-key", failed["generation_error"])
        self.assertEqual(failed["image_path"], item["image_path"])
        self.assertEqual(self.client.get(self.url + "/1/image").content, self.png)
        self.assertEqual(self.client.get("/api/projects/2/assets/1/image").status_code, 404)
        self.assertEqual(self.send.call_count, 2)

    def test_batch_continues_after_bad_image_and_download_has_no_key(self):
        self.send.side_effect = [
            httpx.Response(200, json={"data": [{"b64_json": "YWJj"}]}),
            httpx.Response(200, json={"data": [{"url": "https://cdn.example.org/image"}]}),
            httpx.Response(302, headers={"location": "/signed/image"}),
            httpx.Response(200, content=self.png),
        ]
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("8.8.8.8", 443))]):
            self.assertEqual(self.generate(asset_ids=[1, 2]).status_code, 202)
        progress = self.client.get(self.url + "/progress").json()
        self.assertEqual({r["id"]: r["status"] for r in progress}, {1: "failed", 2: "completed"})
        download = self.send.call_args.args[0]
        self.assertEqual(download.url.path, "/signed/image")
        self.assertEqual(download.headers["Host"], "cdn.example.org")
        self.assertNotIn("authorization", download.headers)
        self.assertEqual(self.client.get(self.url + "/2/image").content, self.png)

    def test_invalid_or_busy_batch_never_sent(self):
        self.assertEqual(self.generate(model="unknown").status_code, 422)
        self.assertEqual(self.generate(asset_ids=[1, 3]).status_code, 404)
        with connect(self.database) as db:
            db.execute("UPDATE assets SET status = 'generating' WHERE id = 2")
            db.commit()
        self.assertEqual(self.generate(asset_ids=[1, 2]).status_code, 409)
        self.send.assert_not_called()
        with TestClient(create_app(self.database)) as client:
            items = client.get(self.url).json()["assets"]
            self.assertEqual([i["status"] for i in items], ["pending", "failed"])
