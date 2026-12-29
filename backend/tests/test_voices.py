import io
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import create_app


def sample():
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        stream.writeframes(bytes(16000))
    return output.getvalue()


def add_voice(client, name, positions=(0,)):
    asset = client.post("/api/projects/1/assets", json=dict(type="character", name=name, prompt="人物")).raise_for_status().json()
    key = asset["id"]
    for pos in positions:
        client.put(f"/api/projects/1/storyboard/{pos}/reference",
                   json=dict(kind="custom", label=name, ids=[key])).raise_for_status()
    data = client.put(f"/api/projects/1/assets/{key}/audio?ext=wav", content=sample()).raise_for_status().json()
    return {"id": key, "audio_path": data["audio_path"]}


class VoiceTests(unittest.TestCase):
    url = "/api/projects/1/assets/2/audio"

    def setUp(self):
        self.db = Path(self.enterContext(TemporaryDirectory())) / "test.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.db)))
        card = dict(name="a.md", content="## 道具\n### PR-01 书\n- 道具生成提示词：书")
        story = dict(name="b.md", content="## 区块1\n开场")
        project = self.client.post("/api/projects", json=dict(title="示例", asset=card, storyboard=story)).raise_for_status().json()
        self.folder = Path(project["storage_path"])
        self.voice = add_voice(self.client, "苏晚")

    def test_storage_preview_replace_delete(self):
        with TestClient(create_app(self.db)) as client:
            asset = client.get("/api/projects/1/assets").json()["assets"][-1]
            self.assertEqual(asset["audio_seconds"], 1)
            self.assertEqual(asset["audio_path"], self.voice["audio_path"])
            self.assertEqual(client.get(self.url).content, sample())
            self.assertEqual(client.get(self.url, headers={"Range": "bytes=0-3"}).content, b"RIFF")
            path = self.folder / self.voice["audio_path"]
            new = client.put(self.url + "?ext=wav", content=sample()).raise_for_status().json()
            self.assertFalse(path.exists())
            self.assertNotEqual(new["audio_path"], self.voice["audio_path"])
            client.delete(self.url).raise_for_status()
            self.assertEqual(client.get(self.url).status_code, 404)
            self.assertIsNone(client.get("/api/projects/1/storyboard").json()["assets"][-1]["audio_path"])

    def test_bad_input_preserves_previous_binding(self):
        for ext in ["mp3", "aac", "wav", "m4a", "mp4"]:
            response = self.client.put(self.url + "?ext=" + ext, content=b"invalid")
            self.assertEqual(response.status_code, 422)
        with patch("backend.api.voices.LIMIT", 8):
            self.assertEqual(self.client.put(self.url + "?ext=wav", content=sample()).status_code, 413)
        for url in ("/api/projects/2/assets/2/audio", "/api/projects/1/assets/1/audio"):
            self.assertEqual(self.client.put(url + "?ext=wav", content=sample()).status_code, 404)
        self.assertEqual(self.client.get(self.url).content, sample())
