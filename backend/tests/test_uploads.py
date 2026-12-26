import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from backend.db.database import connect
from backend.main import create_app
from backend.services.image_requests import ChannelQueue
from backend.services.video_tasks import VideoQueue
from backend.uploaders import UploadManager, UploadResult
from backend.uploaders.expiry import expires_at


class UploadTests(unittest.TestCase):
    url = "/api/settings/runtime"

    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = folder / "image.png"
        self.path.write_bytes(b"source")
        self.db = folder / "test.sqlite3"
        self.app = create_app(self.db)
        self.client = self.enterContext(TestClient(self.app))
        self.uploads = self.app.state.uploaders

    def test_settings(self):
        state = self.app.state
        state.image_queues[1] = ChannelQueue()
        state.video_queues[1] = VideoQueue()
        self.assertFalse(self.client.get(self.url).json()["has_tos_keys"])
        for fields in [dict(video_concurrency=129), dict(poll_interval=0),
                       dict(access_key="test"), dict(url_margin=3600)]:
            self.assertEqual(self.client.put(self.url, json=fields).status_code, 422)
        fields = dict(tos_bucket="test-bucket", image_concurrency=128, video_concurrency=57,
                      upload_concurrency=2, poll_concurrency=7, download_concurrency=1, request_timeout=44)
        response = self.client.put(self.url, json=dict(**fields, access_key="test-ak", secret_key="test-sk"))
        response.raise_for_status()
        self.assertNotIn("test-ak", response.text)
        self.assertNotIn("test-sk", response.text)
        self.assertEqual((state.image_queues[1].limit, state.video_queues[1].limit), (128, 57))
        stages = state.stages
        self.assertEqual((stages.upload.limit, stages.poll.limit, stages.download.limit), (2, 7, 1))
        self.client.put(self.url, json=fields).raise_for_status()
        with TestClient(create_app(self.db)) as other:
            self.assertTrue(other.get(self.url).json()["has_tos_keys"])
            self.assertEqual(other.app.state.uploaders.settings.request_timeout, 44)
            self.assertEqual(other.app.state.stages.poll.limit, 7)
            self.assertFalse(other.put(self.url, json={"clear_keys": True}).json()["has_tos_keys"])

    def test_expiry(self):
        self.assertEqual(expires_at("https://test/?q-sign-time=1%3B90&q-key-time=1%3B99", 42), 90)
        for prefix in ("X-Tos", "X-Amz"):
            url = f"https://test/?{prefix}-Date=19700101T000100Z&{prefix}-Expires=3600"
            self.assertEqual(expires_at(url, 42), 3660)
        self.assertEqual(expires_at("https://test/?q-sign-time=bad", 42), 0)
        self.assertEqual(expires_at("https://test/", 42), 42)

    def test_shared_cache(self):
        other = self.path.with_name("copy.png")
        other.write_bytes(self.path.read_bytes())
        adapter = Mock()
        adapter.scope.return_value = "test"
        def send(*args):
            time.sleep(0.04)
            return UploadResult("https://test/file")
        adapter.upload.side_effect = send
        self.uploads.providers["test"] = adapter
        with ThreadPoolExecutor(12) as pool:
            results = list(pool.map(lambda p: self.uploads.upload("test", p), [self.path, other] * 6))
        self.assertEqual(len(set(results)), 1)
        restarted = UploadManager(self.db, self.uploads.settings)
        restarted.providers["test"] = adapter
        restarted.upload("test", other)
        self.assertEqual(adapter.upload.call_count, 1)
        with connect(self.db) as db, db:
            db.execute("UPDATE upload_cache SET expires_at=?", (int(time.time()) + 30,))
        restarted.upload("test", other)
        self.assertEqual(adapter.upload.call_count, 2)
        other.write_bytes(b"changed")
        adapter.upload.side_effect = [OSError(), UploadResult("https://test/new")]
        with self.assertRaises(OSError):
            restarted.upload("test", other)
        self.assertEqual(restarted.upload("test", other).url, "https://test/new")

    @patch("tos.TosClientV2")
    def test_tos(self, factory):
        client = factory.return_value
        client.pre_signed_url.return_value.signed_url = "https://test/file"
        fields = dict(tos_bucket="test-bucket", access_key="test-ak", secret_key="test-sk")
        self.client.put(self.url, json=fields).raise_for_status()
        first = self.uploads.upload("tos", self.path)
        self.assertEqual(first, self.uploads.upload("tos", self.path))
        with connect(self.db) as db, db:
            db.execute("UPDATE upload_cache SET expires_at=0")
        self.uploads.upload("tos", self.path)
        client.head_object.assert_called_once_with("test-bucket", first.object_key)
        self.assertEqual(client.put_object.call_count, 1)
        self.assertEqual(client.pre_signed_url.call_count, 2)
        self.client.put(self.url, json=dict(fields, tos_bucket="other-bucket")).raise_for_status()
        self.uploads.upload("tos", self.path)
        self.assertEqual(client.put_object.call_count, 2)
        self.client.put(self.url, json={"clear_keys": True}).raise_for_status()
        with connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM upload_cache").fetchone()[0], 0)
