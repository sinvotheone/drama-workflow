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
