import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.main import create_app
from backend.plugins import Capabilities, Reference, VideoModel, VideoRequest
from backend.protocols.base import Connection

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/video-plugins/local-demo"


class PluginTests(unittest.TestCase):
    url = "/api/settings/channels"

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.database = self.root / "studio.sqlite3"
        self.folder = shutil.copytree(EXAMPLE, self.root / "plugins/video/demo")
        self.app = create_app(self.database)
        self.client = self.enterContext(TestClient(self.app))

    def report(self):
        return self.client.get(self.url + "/plugins").json()

    def switch(self, enabled=True):
        plugin = self.report()["plugins"][0]
        return self.client.put(self.url + "/plugins/local-demo",
                               json={"enabled": enabled, "fingerprint": plugin["fingerprint"]})

    def test_enable_models_channel_and_restart(self):
        draft = dict(name="视频", kind="video", base_url="https://example.org",
                     protocol_id="local-demo", api_key="test-key")
        self.assertEqual(self.client.post(self.url, json=draft).status_code, 422)
        self.switch().raise_for_status()
        self.assertEqual(self.client.get(self.url + "/protocols").json()["video"][-1]["id"], "local-demo")
        self.assertEqual(self.client.post(self.url, json=draft | dict(kind="image")).status_code, 422)
        endpoint = self.url + "/video-models?protocol_id=local-demo"
        models = self.client.post(endpoint, json={"base_url": draft["base_url"]}).json()
        self.assertEqual([m["capabilities"]["max_images"] for m in models], [3, 0])
        channel = self.client.post(self.url, json=draft | dict(models=[models[0]["id"]])).json()
        saved = {"channel_id": channel["id"]}
        with TestClient(create_app(self.database)) as restarted:
            self.assertEqual(restarted.post(endpoint, json=saved).json(), models)
            self.assertEqual(restarted.post(endpoint, json=saved | dict(base_url="https://other.org")).status_code, 422)
        self.switch(False).raise_for_status()
        self.assertEqual(self.client.post(endpoint, json=saved).status_code, 422)
        self.assertEqual(self.client.get(self.url).json(), [channel])

    def test_source_is_read_only_and_scoped_to_scanned_plugins(self):
        base = self.url + "/plugins/"
        builtin = self.client.get(base + "tianyue/source")
        self.assertEqual(builtin.headers["cache-control"], "no-store")
        self.assertIn("class Tianyue(VideoPlugin)", builtin.json()["source"])
        self.assertEqual(self.client.get(base + "unknown/source").status_code, 404)
        path = self.folder / "main.py"
        path.write_text("raise SystemExit(1)", encoding="utf8")
        url = base + "local-demo/source"
        self.assertEqual(self.client.get(url).status_code, 409)
        self.client.post(base + "scan").raise_for_status()
        info = self.client.get(url).json()
        self.assertFalse(info["enabled"])
        self.assertEqual(info["source"], "raise SystemExit(1)")
        self.assertEqual(info["manifest"], (self.folder / "manifest.json").read_text(encoding="utf8"))

    def test_new_code_requires_explicit_approval(self):
        self.switch().raise_for_status()
        code = self.folder / "main.py"
        marker = self.folder / "loaded"
        with code.open("a", encoding="utf8") as f:
            f.write("\nPath(__file__).with_name('loaded').touch()\n")
        self.assertEqual(self.switch().status_code, 422)
        report = self.client.post(self.url + "/plugins/scan").json()
        self.assertFalse(report["plugins"][0]["enabled"])
        self.assertFalse(marker.exists())
        self.switch().raise_for_status()
        self.assertTrue(marker.exists())

    def test_invalid_plugins_and_duplicate_ids_are_isolated(self):
        other = self.folder.parent / "bad"
        other.mkdir()
        (other / "manifest.json").write_text("{}")
        report = self.client.post(self.url + "/plugins/scan").json()
        self.assertEqual(len(report["errors"]), 1)
        (self.folder / "main.py").write_text("class Plugin: pass")
        self.client.post(self.url + "/plugins/scan")
        self.assertEqual(self.switch().status_code, 422)
        shutil.copytree(EXAMPLE, self.folder.parent / "duplicate")
        report = self.client.post(self.url + "/plugins/scan").json()
        self.assertEqual(report["plugins"], [])
        self.assertEqual(len(report["errors"]), 2)

    def test_reference_order_and_model_limits(self):
        self.switch().raise_for_status()
        plugin = self.app.state.video_plugins.create("local-demo", Connection("https://example.org", ""))
        model = plugin.get_models()[0]
        refs = [Reference(kind="image", path=Path(path)) for path in ("b.png", "a.png")]
        fields = dict(model=model.id, prompt="测试", duration=5, resolution="720p",
                      aspect_ratio="16:9", mode="reference")
        req = VideoRequest(**fields, references=refs)
        req.validate_for(model)
        self.assertEqual(plugin.prepare_references(req)["files"], ["b.png", "a.png"])
        for changes in (dict(duration=30), dict(mode="text"), dict(resolution="4K"), dict(references=refs * 2)):
            with self.assertRaises(ValueError):
                VideoRequest(**(fields | dict(references=refs) | changes)).validate_for(model)
        caps = Capabilities(**(model.capabilities.model_dump() | dict(
            max_audios=2, audio_requires_image=True, max_audio_seconds=10)))
        audio_model = VideoModel(id=model.id, name=model.name, capabilities=caps)
        audio = Reference(kind="audio", path=Path("speech.wav"), seconds=6)
        for invalid in ([audio], [*refs, audio, audio]):
            with self.assertRaises(ValueError):
                VideoRequest(**fields, references=invalid).validate_for(audio_model)
        VideoRequest(**fields, references=[*refs, audio]).validate_for(audio_model)
