import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.db.database import connect
from backend.main import create_app
from backend.protocols.base import ImageParams
from backend.services.image_requests import build_image_request


class ProtocolTests(unittest.TestCase):
    url = "/api/settings/channels"

    def setUp(self):
        self.db = Path(self.enterContext(TemporaryDirectory())) / "test.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.db)))
        self.channel = dict(name="测试", kind="image", models=["gpt-image-2"],
                            base_url="https://example.org/gateway/v1/", api_key="test-key")

    def test_kind_switch_and_validation(self):
        catalog = self.client.get(self.url + "/protocols").json()
        self.assertIn("gpt_image_json", [entry["id"] for entry in catalog["image"]])
        self.assertNotIn("gpt_image_json", [entry["id"] for entry in catalog["video"]])
        channel = self.client.post(self.url, json=self.channel).json()
        self.assertEqual(channel["protocol_id"], "gpt_image_json")
        self.assertNotIn("api_key", channel)
        url = self.url + "/" + str(channel["id"])
        video = self.channel | dict(kind="video", api_key="")
        for invalid in ("missing", "gpt_image_json"):
            self.assertEqual(self.client.put(url, json=video | dict(protocol_id=invalid)).status_code, 422)
        updated = self.client.put(url, json=video).json()
        self.assertIsNone(updated["protocol_id"])
        self.assertTrue(updated["has_api_key"])
        self.assertEqual(self.client.get(self.url).json(), [updated])
        with connect(self.db) as db, self.assertRaises(ValueError):
            build_image_request(db, channel["id"], ImageParams("gpt-image-2", "教室"))

    def test_image_request(self):
        channel = self.client.post(self.url, json=self.channel).json()
        params = ImageParams("gpt-image-2", "教室")
        with connect(self.db) as db:
            request = build_image_request(db, channel["id"], params)
        self.assertEqual(str(request.url), "https://example.org/gateway/v1/images/generations")
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.headers["Authorization"], "Bearer test-key")
        self.assertEqual(request.headers["Content-Type"], "application/json")
        self.assertEqual(json.loads(request.content), dict(model=params.model, prompt="教室", n=1, size="2560x1440"))
        config = self.channel | dict(base_url="https://example.org", protocol_id="gpt_image_json")
        other = self.client.post(self.url, json=config).json()
        params = ImageParams("gpt-image-2", "讲台", "9:16", "4K", (("image/png", b"abc"),))
        with connect(self.db) as db:
            request = build_image_request(db, other["id"], params)
        self.assertEqual(str(request.url), "https://example.org/v1/images/generations")
        payload = json.loads(request.content)
        self.assertEqual(payload["size"], "2160x3840")
        self.assertEqual(payload["image"], ["data:image/png;base64,YWJj"])
