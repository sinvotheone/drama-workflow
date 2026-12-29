import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Lock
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
            project = self.client.post("/api/projects", json=dict(title=title, asset=card, storyboard=card)).raise_for_status().json()
            if title == "甲":
                self.folder = Path(project["storage_path"])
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

    def test_batch_uses_one_request_per_asset_and_saves_every_image(self):
        red = BytesIO()
        Image.new("RGB", (8, 8), "red").save(red, "PNG")
        expected = [self.png, red.getvalue(), self.png, red.getvalue()]
        self.send.side_effect = lambda _: httpx.Response(200, json={
            "data": [{"b64_json": b64encode(content).decode()} for content in expected],
        })
        self.assertEqual(self.generate(asset_ids=[1, 2], n=4).json(), {"queued": 2})
        self.assertEqual(self.send.call_count, 2)
        self.assertTrue(all(json.loads(call.args[0].content)["n"] == 4 for call in self.send.call_args_list))
        for asset_id in (1, 2):
            versions = self.client.get(f"{self.url}/{asset_id}/images").raise_for_status().json()
            self.assertEqual([(self.folder / item["image_path"]).read_bytes() for item in versions], expected)
            self.assertEqual(self.client.get(f"{self.url}/{asset_id}/image").content, expected[-1])

    def test_incomplete_response_keeps_images_and_retry_uses_same_n(self):
        self.send.side_effect = [
            httpx.Response(200, json={"data": [{"b64_json": "YWJj"}, {"url": "https://cdn.example.org/image"}]}),
            httpx.Response(200, content=self.png),
            httpx.Response(429),
        ]
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("8.8.8.8", 443))]):
            self.generate(n=2).raise_for_status()
        asset = self.client.get(self.url).json()["assets"][0]
        self.assertEqual(asset["status"], "failed")
        self.assertIn("仅保存 1 张", asset["generation_error"])
        self.assertEqual(len(self.client.get(self.url + "/1/images").json()), 1)
        self.assertEqual(self.send.call_count, 2)
        self.client.post("/api/tasks/image/1/retry").raise_for_status()
        self.assertEqual(json.loads(self.send.call_args.args[0].content)["n"], 2)

    def test_invalid_image_count_is_rejected(self):
        for n in (0, 11, 1.5, True, "4"):
            self.assertEqual(self.generate(n=n).status_code, 422)
        self.send.assert_not_called()

    def test_images_are_saved_by_asset_type(self):
        for kind, directory in (("character", "characters"), ("scene", "scenes"), ("prop", "props")):
            with self.subTest(kind=kind):
                asset = self.client.post(self.url, json={
                    "type": kind, "name": kind, "prompt": kind,
                }).raise_for_status().json()
                self.send.return_value = httpx.Response(200, json={
                    "data": [{"b64_json": b64encode(self.png).decode()}],
                })
                self.generate(asset_ids=[asset["id"]]).raise_for_status()
                url = f"{self.url}/{asset['id']}"
                version = self.client.get(url + "/images").raise_for_status().json()[0]
                self.assertEqual(Path(version["image_path"]).parent, Path("images") / directory)
                self.assertEqual(self.client.get(url + "/image").content, self.png)

    def upload_reference(self, asset=1, content=None):
        return self.client.post(
            f"{self.url}/{asset}/references", params={"name": "设定.png"},
            content=self.png if content is None else content,
        ).raise_for_status().json()

    def test_reference_images_are_sent_in_order_and_pinned_for_retry(self):
        first = BytesIO()
        Image.new("RGB", (8, 8), "red").save(first, "PNG")
        blue = self.upload_reference()
        red = self.upload_reference(content=first.getvalue())
        refs = [red["id"], blue["id"]]
        expected = ["data:image/png;base64," + b64encode(data).decode() for data in (first.getvalue(), self.png)]
        self.send.return_value = httpx.Response(429)
        self.generate(asset_references={1: refs}).raise_for_status()
        self.assertEqual(json.loads(self.send.call_args.args[0].content)["image"], expected)
        snapshot = self.client.get("/api/tasks/image/1").raise_for_status().json()["snapshot"]
        self.assertEqual(snapshot["asset_references"], {"1": refs})
        self.assertNotIn("base64", json.dumps(snapshot))

        ref_url = f"{self.url}/1/references/{red['id']}"
        self.assertEqual(self.client.get(ref_url).content, first.getvalue())
        self.client.delete(ref_url).raise_for_status()
        self.assertEqual(self.client.get(ref_url).status_code, 404)
        self.assertEqual(self.generate(asset_references={1: refs}).status_code, 422)
        self.send.return_value = self.success
        self.client.post("/api/tasks/image/1/retry").raise_for_status()
        self.assertEqual(json.loads(self.send.call_args.args[0].content)["image"], expected)

    def test_copy_and_batch_reference_isolation(self):
        self.send.return_value = self.success
        self.generate().raise_for_status()
        relative = self.client.get(self.url).json()["assets"][0]["image_path"]
        copy_url = self.url + "/2/references/copy"
        self.assertEqual(self.client.post(copy_url, json={"asset_id": 3, "image_path": relative}).status_code, 422)
        copied = self.client.post(copy_url, json={"asset_id": 1, "image_path": relative}).raise_for_status().json()
        (self.folder / relative).unlink()
        self.assertEqual(self.generate(asset_references={1: [copied["id"]]}).status_code, 422)
        self.assertEqual(self.generate(asset_references={2: [copied["id"]]}).status_code, 422)
        self.assertEqual(self.send.call_count, 1)
        self.send.side_effect = lambda request: httpx.Response(200, json={
            "data": [{"b64_json": b64encode(self.png).decode()}]})
        self.generate(asset_ids=[1, 2], asset_references={2: [copied["id"]]}).raise_for_status()
        payloads = {p["prompt"]: p for p in (json.loads(c.args[0].content) for c in self.send.call_args_list[-2:])}
        self.assertNotIn("image", payloads["书本"])
        self.assertEqual(payloads["铅笔"]["image"], ["data:image/png;base64," + b64encode(self.png).decode()])

    def test_channel_reference_limit_and_opt_out(self):
        channel = self.options["channel_id"]
        channel_url = f"/api/settings/channels/{channel}"
        draft = dict(name="图", kind="image", base_url="https://example.org", models=["gpt-image-2"])
        refs = [self.upload_reference()["id"] for _ in range(5)]
        self.assertEqual(self.generate(asset_references={1: refs}).status_code, 422)
        updated = self.client.put(channel_url, json=draft | {"max_reference_images": 5}).raise_for_status().json()
        self.assertEqual(updated["max_reference_images"], 5)
        self.send.return_value = self.success
        self.generate(asset_references={1: refs}).raise_for_status()
        self.assertEqual(len(json.loads(self.send.call_args.args[0].content)["image"]), 5)
        self.client.put(channel_url, json=draft | {"max_reference_images": 0}).raise_for_status()
        self.assertEqual(self.generate(asset_references={1: refs[:1]}).status_code, 422)
        self.send.return_value = httpx.Response(429)
        self.generate().raise_for_status()
        self.assertNotIn("image", json.loads(self.send.call_args.args[0].content))

    def test_legacy_reference_snapshot_can_retry(self):
        self.send.return_value = self.success
        self.generate(asset_ids=[2]).raise_for_status()
        relative = self.client.get(self.url).json()["assets"][1]["image_path"]
        self.send.return_value = httpx.Response(429)
        self.generate().raise_for_status()
        with connect(self.database) as db, db:
            snapshot = json.loads(db.execute("SELECT snapshot FROM image_tasks WHERE id=2").fetchone()[0])
            snapshot.pop("asset_references")
            snapshot["references"] = [{"id": 2, "image_path": relative}]
            db.execute("UPDATE image_tasks SET snapshot=? WHERE id=2", (json.dumps(snapshot),))
        self.send.return_value = self.success
        self.client.post("/api/tasks/image/2/retry").raise_for_status()
        self.assertEqual(json.loads(self.send.call_args.args[0].content)["image"],
                         ["data:image/png;base64," + b64encode(self.png).decode()])

    def test_manual_asset_in_batch(self):
        asset = self.client.post(self.url, json=dict(type="character", name="学员", variant="群像",
                                                     prompt="校园合影")).raise_for_status().json()
        self.send.side_effect = lambda request: httpx.Response(200, json={"data": [{"b64_json": b64encode(self.png).decode()}]})
        self.assertEqual(self.generate(asset_ids=[1, asset["id"]]).json(), {"queued": 2})
        self.assertEqual({json.loads(c.args[0].content)["prompt"] for c in self.send.call_args_list}, {"校园合影", "书本"})
        self.assertEqual(self.client.get(self.url).json()["assets"][-1]["status"], "completed")

    def test_save_and_failed_regeneration(self):
        self.send.return_value = self.success
        self.assertEqual(self.generate(asset_ids=[1, 1]).json(), {"queued": 1})
        request = self.send.call_args.args[0]
        self.assertEqual(request.headers["Authorization"], "Bearer test-key")
        self.assertEqual(json.loads(request.content), dict(model="gpt-image-2", prompt="书本", n=1, size="1440x2560"))
        item = self.client.get(self.url).json()["assets"][0]
        self.assertEqual(item["status"], "completed")
        self.assertEqual((self.folder / item["image_path"]).read_bytes(), self.png)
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
            # The sequential response mock requires requests in storyboard-independent asset order.
            self.assertEqual(self.generate(asset_ids=[1, 2], concurrency=1).status_code, 202)
        progress = self.client.get(self.url + "/progress").json()
        self.assertEqual({r["id"]: r["status"] for r in progress}, {1: "failed", 2: "completed"})
        download = self.send.call_args.args[0]
        self.assertEqual(download.url.path, "/signed/image")
        self.assertEqual(download.headers["Host"], "cdn.example.org")
        self.assertNotIn("authorization", download.headers)
        self.assertEqual(self.client.get(self.url + "/2/image").content, self.png)

    def test_prompt_and_image_selection_are_independent(self):
        url = self.url + "/1"
        self.send.return_value = self.success
        self.generate().raise_for_status()
        self.assertEqual(self.client.patch(url + "/prompt", json={"prompt": " "}).status_code, 422)
        self.assertEqual(self.client.patch("/api/projects/2/assets/1/prompt", json={"prompt": "测试"}).status_code, 404)
        self.client.patch(url + "/prompt", json={"prompt": "  新书  "}).raise_for_status()
        self.send.return_value = httpx.Response(200, json={"data": [{"b64_json": b64encode(self.png).decode()}]})
        self.generate().raise_for_status()
        self.assertEqual(json.loads(self.send.call_args.args[0].content)["prompt"], "新书")
        first, second = self.client.get(url + "/images").json()
        self.assertEqual(first["image_path"], "images/props/书_PR-01_001.png")
        self.assertEqual(second["image_path"], "images/props/书_PR-01_002.png")
        self.assertEqual(self.client.get(self.url).json()["assets"][0]["image_path"], second["image_path"])
        suffix = "/images/" + str(first["id"])
        self.assertEqual(self.client.put(self.url + "/2" + suffix).status_code, 404)
        self.assertEqual(self.client.put("/api/projects/2/assets/1" + suffix).status_code, 404)
        self.client.put(url + suffix).raise_for_status()
        with TestClient(create_app(self.database)) as reopened:
            asset = reopened.get(self.url).json()["assets"][0]
            self.assertEqual(asset["image_path"], first["image_path"])
            self.assertEqual(asset["prompt"], "新书")
            self.assertIn("书本", reopened.get("/api/projects/1").json()["asset_content"])
        self.assertEqual(self.send.call_count, 2)

    def test_named_image_handles_windows_characters_and_existing_files(self):
        with connect(self.database) as db:
            db.execute("UPDATE assets SET name = '陈知年', variant = '9岁｜常态/室内', asset_code = 'CH-01-V01' WHERE id = 1")
            db.commit()
        folder = self.folder / "images" / "props"
        folder.mkdir()
        existing = folder / "陈知年_9岁_常态_室内_CH-01-V01_001.png"
        existing.write_bytes(b"original")
        self.send.return_value = self.success
        self.generate().raise_for_status()
        self.assertEqual(existing.read_bytes(), b"original")
        self.assertEqual((folder / "陈知年_9岁_常态_室内_CH-01-V01_002.png").read_bytes(), self.png)

    def test_v12_recovers_earlier_files(self):
        self.send.return_value = self.success
        self.generate().raise_for_status()
        folder = self.folder / "images"
        relative = self.client.get(self.url).json()["assets"][0]["image_path"]
        legacy = "images/" + relative.rsplit("/", 1)[-1]
        (self.folder / relative).rename(self.folder / legacy)
        (folder / ("1-" + "b" * 32 + ".png")).write_bytes(self.png)
        (folder / ("3-" + "a" * 32 + ".png")).write_bytes(self.png)
        with connect(self.database) as db:
            db.execute("UPDATE assets SET image_path=? WHERE id=1", (legacy,))
            db.commit()
            db.executescript("ALTER TABLE assets DROP COLUMN audio_path; ALTER TABLE assets DROP COLUMN audio_seconds; DROP TABLE asset_references; ALTER TABLE model_channels DROP COLUMN max_reference_images; DROP TABLE jianying_settings; DROP TABLE image_tasks; DROP TABLE video_styles; DROP TABLE storyboard_prompts; DROP TABLE runtime_settings; DROP TABLE upload_cache; DROP TABLE video_tasks; DROP TABLE storyboard_choices; DROP TABLE asset_images; PRAGMA user_version = 12;")
        with TestClient(create_app(self.database)) as reopened:
            self.assertEqual(len(reopened.get(self.url + "/1/images").json()), 2)
            self.assertEqual(reopened.get(self.url + "/1/image").content, self.png)
            self.assertEqual(reopened.get("/api/projects/2/assets/3/images").json(), [])

    def test_task_cancellation_and_retry_snapshot(self):
        started, release = Event(), Event()

        def respond(req):
            started.set()
            release.wait(10)
            return httpx.Response(429)

        self.send.side_effect = respond
        with ThreadPoolExecutor(1) as workers:
            run = workers.submit(self.generate, asset_ids=[1, 2], concurrency=1)
            try:
                self.assertTrue(started.wait(8))
                self.assertEqual(self.client.get("/api/tasks/count").json(), 2)
                result = self.client.get("/api/tasks?project=1&kind=image&status=queued").raise_for_status().json()
                self.assertEqual(result["counts"], {"queued": 1, "active": 1})
                self.assertEqual(result["items"][0]["id"], 2)
                self.assertEqual(self.client.post("/api/tasks/image/1/cancel").status_code, 409)
                self.client.post("/api/tasks/image/2/cancel").raise_for_status()
            finally:
                release.set()
            run.result().raise_for_status()
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(self.client.get(self.url).json()["assets"][1]["status"], "pending")
        self.assertEqual(self.client.get("/api/tasks?project=2").json()["items"], [])
        self.assertNotIn("test-key", self.client.get("/api/tasks/image/1").text)
        self.client.patch(self.url + "/1/prompt", json={"prompt": "变更"}).raise_for_status()
        self.send.side_effect = None
        self.send.return_value = self.success
        self.client.post("/api/tasks/image/1/retry").raise_for_status()
        self.assertEqual(json.loads(self.send.call_args.args[0].content)["prompt"], "书本")
        self.assertEqual(self.client.get("/api/tasks/image/3/file").content, self.png)
        self.assertEqual(self.client.post("/api/tasks/image/1/retry").status_code, 409)
        self.assertEqual(self.client.get("/api/tasks/count").json(), 0)
        self.assertEqual(self.client.get("/api/tasks?size=1&page=2").json()["items"][0]["status"], "cancelled")

    def test_channel_concurrency_across_projects(self):
        started = Barrier(3)
        release = Event()
        extra = Event()
        lock = Lock()
        calls = 0

        def respond(request):
            nonlocal calls
            with lock:
                calls += 1
                number = calls
            if number <= 2:
                started.wait(timeout=5)
                release.wait(timeout=5)
            else:
                extra.set()
            if number == 1:
                return httpx.Response(429)
            return httpx.Response(200, json={"data": [{"b64_json": b64encode(self.png).decode()}]})

        self.send.side_effect = respond
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(self.generate, asset_ids=[1, 2], concurrency=2)
            try:
                started.wait(timeout=5)
                second = workers.submit(self.client.post, "/api/projects/2/assets/generate",
                                        json=self.options | dict(asset_ids=[3, 4], concurrency=2))
                for _ in range(50):
                    rows = self.client.get("/api/projects/2/assets/progress").json()
                    if all(row["status"] == "queued" for row in rows):
                        break
                    extra.wait(0.02)
                self.assertEqual([r["status"] for r in rows], ["queued", "queued"])
                self.assertFalse(extra.wait(0.15))
            finally:
                release.set()
            self.assertEqual(first.result().status_code, 202)
            self.assertEqual(second.result().status_code, 202)
        self.assertEqual(calls, 4)
        self.assertEqual([r["status"] for r in self.client.get("/api/projects/2/assets/progress").json()],
                         ["completed", "completed"])

    def test_128_simultaneous_requests(self):
        with connect(self.database) as db:
            db.executemany("""
                INSERT INTO assets (project_id, asset_code, asset_type, name, prompt, prompt_lines, position)
                VALUES (1, ?, 'prop', '书', '书本', '[]', ?)
            """, [(f"PR-{i}", i) for i in range(10, 136)])
            db.commit()
            ids = [row[0] for row in db.execute("SELECT id FROM assets WHERE project_id = 1")]
        self.assertEqual(len(ids), 128)
        barrier = Barrier(128, timeout=15)

        def respond(request):
            barrier.wait()
            return httpx.Response(200, json={"data": [{"b64_json": b64encode(self.png).decode()}]})

        self.send.side_effect = respond
        self.assertEqual(self.generate(asset_ids=ids, concurrency=128).status_code, 202)
        self.assertFalse(barrier.broken)
        self.assertEqual(self.send.call_count, 128)
        self.assertEqual({row["status"] for row in self.client.get(self.url + "/progress").json()}, {"completed"})

    def test_invalid_concurrency_rejected(self):
        for invalid in (0, -1, 129, 1.5, True):
            self.assertEqual(self.generate(concurrency=invalid).status_code, 422)
        self.send.assert_not_called()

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
