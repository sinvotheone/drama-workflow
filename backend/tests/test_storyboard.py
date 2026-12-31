import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.main import create_app

CARD = """## 角色
### CH-01 小林
#### CH-01-V01 小林｜常态
- 完整生图提示词：常态
#### CH-01-V02 小林｜冬衣
- 完整生图提示词：冬衣
### CH-02 小叶
#### CH-02-V01 小叶｜常态
- 完整生图提示词：常态
## 场景
### SC-01 家里卧房
- 场景生成提示词：屋子
- 正面构图提示：平视
### SC-02 家里卧房（夜）
- 场景生成提示词：夜
- 正面构图提示：平视"""

STORY = """## 区块1（30秒）
人物：小林，小叶，系统，群演：甲，乙
【镜头1｜S1｜5秒】
场景：家里卧房·内景·日。屋子。
【镜头2｜S2｜4秒】
场景：家里卧房·内景·日。窗户。
【镜头3｜S3｜4秒】
场景：家里卧房·内景·夜。
## 区块2（10秒）
人物：小林
场景：家中卧房·日。
## 区块3
人物：小林（冬衣）
场景：家里卧房"""


class StoryboardTests(unittest.TestCase):
    url = "/api/projects/1/storyboard"

    def setUp(self):
        self.db = Path(self.enterContext(TemporaryDirectory())) / "test.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.db)))
        for title in ("甲", "乙"):
            result = self.client.post("/api/projects", json=dict(title=title,
                asset=dict(name="a.md", content=CARD), storyboard=dict(name="b.md", content=STORY)))
            result.raise_for_status()

    def test_blocks_and_ambiguity(self):
        first, second, third = self.client.get(self.url).json()["blocks"]
        self.assertEqual(first["shots"], 3)
        lin, ye, system, extra1, extra2, day, night = first["refs"]
        self.assertEqual(lin["ids"], [])
        self.assertEqual(lin["candidates"], [1, 2])
        self.assertEqual(ye["ids"], [3])
        self.assertEqual(system["ids"], [])
        self.assertEqual((extra1["kind"], extra2["kind"]), ("extra", "extra"))
        self.assertEqual(day["shots"], ["1", "2"])
        self.assertEqual(day["ids"], [4])
        self.assertEqual(night["ids"], [5])
        self.assertEqual(second["refs"][1]["ids"], [])
        self.assertTrue(second["refs"][1]["candidates"])
        self.assertEqual(third["refs"][0]["ids"], [2])
        self.assertEqual(third["refs"][1]["ids"], [])

    def test_create_empty_manual_block_and_edit_it(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 201)
        created = response.json()
        self.assertEqual(created, {"position": 3, "title": "区块4（手动新增）"})
        block = self.client.get(self.url).json()["blocks"][created["position"]]
        self.assertEqual(block["content"], "")
        self.assertEqual(block["refs"], [])
        prompt = "人物：小林（冬衣）\n【镜头1｜S1｜2秒】\n动作：走进房间。"
        self.client.put(self.url + f"/{created['position']}/prompt", json={"content": prompt}).raise_for_status()
        block = self.client.get(self.url).json()["blocks"][created["position"]]
        self.assertEqual(block["content"], prompt)
        self.assertEqual(block["refs"][0]["ids"], [2])

    def test_create_block_for_missing_project(self):
        response = self.client.post("/api/projects/999/storyboard")
        self.assertEqual(response.status_code, 404)

    def test_multi_select_ignore_reset_and_isolation(self):
        url = self.url + "/0/reference"
        def save(ids):
            return self.client.put(url, json=dict(kind="character", label="小林", ids=ids))
        for ids in ([4], [6]):
            self.assertEqual(save(ids).status_code, 422)
        save([2, 1]).raise_for_status()
        with TestClient(create_app(self.db)) as reopened:
            first, second, _ = reopened.get(self.url).json()["blocks"]
            self.assertEqual(first["refs"][0]["ids"], [2, 1])
            self.assertEqual(second["refs"][0]["ids"], [])
        save([]).raise_for_status()
        self.assertTrue(self.client.get(self.url).json()["blocks"][0]["refs"][0]["manual"])
        save(None).raise_for_status()
        self.assertFalse(self.client.get(self.url).json()["blocks"][0]["refs"][0]["manual"])

    def test_prompt_override_uses_updated_references_and_restores(self):
        url = self.url + "/0/prompt"
        for content in (" ", "## 区块2", "正文\n## 区块3"):
            self.assertEqual(self.client.put(url, json=dict(content=content)).status_code, 422)
        text = "人物：小林，小叶（常态）\n【镜头1】\n新正文"
        self.client.put(self.url + "/0/reference", json=dict(kind="character", label="小林", ids=[2])).raise_for_status()
        self.client.put(url, json=dict(content=text)).raise_for_status()
        with TestClient(create_app(self.db)) as client:
            first = client.get(self.url).json()["blocks"][0]
            self.assertEqual(first["content"], text)
            self.assertEqual(first["shots"], 1)
            self.assertEqual([ref["ids"] for ref in first["refs"]], [[2], [3]])
            self.assertEqual(client.get("/api/projects/1").json()["storyboard_content"], STORY)
            self.assertIsNone(client.get("/api/projects/2/storyboard").json()["blocks"][0]["original"])
            client.put(self.url + "/0/reference", json=dict(kind="character", label="小叶（常态）", ids=[])).raise_for_status()
            client.put(url, json=dict(content=None)).raise_for_status()
            restored = client.get(self.url).json()["blocks"][0]
            self.assertEqual(restored["content"], first["original"])
            self.assertIsNone(restored["original"])

    def test_custom_reference(self):
        assets = "/api/projects/1/assets"
        def add(kind, name, variant=None):
            return self.client.post(assets, json=dict(type=kind, name=name, variant=variant, prompt="新提示词"))
        q = add("character", "小叶", "Q版").raise_for_status().json()["id"]
        prop = add("prop", "扇子").raise_for_status().json()["id"]
        self.assertEqual(add("character", "小叶", "Q版").status_code, 409)
        self.assertEqual(add("scene", " ").status_code, 422)
        self.assertEqual(self.client.get(assets).json()["character_count"], 2)
        url = self.url + "/0/reference"
        data = dict(kind="custom", label="林中众人", ids=[prop, q, q])
        for ids in ([], [6], [9999]):
            self.assertEqual(self.client.put(url, json=dict(data, ids=ids)).status_code, 422)
        self.client.put(url, json=data).raise_for_status()
        self.assertEqual(self.client.put(url, json=data).status_code, 409)
        self.client.put(url, json=dict(data, previous_label=data["label"], label="群像")).raise_for_status()
        self.client.put(self.url + "/0/prompt", json=dict(content="人物：小叶")).raise_for_status()
        with TestClient(create_app(self.db)) as client:
            board = client.get(self.url).json()
            auto, custom = board["blocks"][0]["refs"]
            self.assertEqual(auto["ids"], [3])
            self.assertEqual(custom["ids"], [prop, q])
            self.assertEqual(custom["label"], "群像")
            self.assertIn(prop, [a["id"] for a in board["assets"]])
            self.assertFalse(any(x["kind"] == "custom" for x in board["blocks"][1]["refs"]))
            client.put(url, json=dict(data, label="群像", ids=None)).raise_for_status()
            self.assertEqual(len(client.get(self.url).json()["blocks"][0]["refs"]), 1)
