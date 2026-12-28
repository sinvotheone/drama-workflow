import unittest

from backend.services.asset_extraction import extract


class AssetExtractionTests(unittest.TestCase):
    def test_extracts_supported_assets_and_preserves_prompt_lines(self):
        source = """## 一、场景
### SC-01 教室
- 场景生成提示词（全部视角共用）：午后教室
木质课桌
- 正面构图提示：窗户在左侧
## 二、道具
### PR-01 笔记本
- 道具生成提示词：蓝色封面
## 三、人物
### CH-01 林夏
#### CH-01-V1 林夏｜校服
- 完整生图提示词：蓝白校服
#### CH-01-V2 林夏｜便服
- 完整生图提示词：浅色衬衫
## 系统
### SYS-01 系统面板
- 完整生图提示词：蓝色面板
"""
        result = extract(source)
        self.assertEqual(result["counts"], {"scene": 1, "prop": 1, "character": 2})
        self.assertEqual(result["character_count"], 1)
        self.assertEqual(result["assets"], [
            {"type": "scene", "code": "SC-01", "name": "教室", "variant": None,
             "prompt": "午后教室\n木质课桌\n窗户在左侧", "prompt_lines": [3, 5]},
            {"type": "prop", "code": "PR-01", "name": "笔记本", "variant": None,
             "prompt": "蓝色封面", "prompt_lines": [8]},
            {"type": "character", "code": "CH-01-V1", "name": "林夏", "variant": "校服",
             "prompt": "蓝白校服", "prompt_lines": [12]},
            {"type": "character", "code": "CH-01-V2", "name": "林夏", "variant": "便服",
             "prompt": "浅色衬衫", "prompt_lines": [14]},
        ])

    def test_rejects_missing_required_prompt(self):
        with self.assertRaisesRegex(ValueError, "缺少 正面构图提示"):
            extract("## 场景\n### SC-01 教室\n- 场景生成提示词：午后教室")

    def test_rejects_duplicate_asset_codes(self):
        with self.assertRaisesRegex(ValueError, "编号重复 PR-01"):
            extract("""## 道具
### PR-01 笔记本
- 道具生成提示词：蓝色封面
### PR-01 铅笔
- 道具生成提示词：木质铅笔
""")

    def test_rejects_variant_for_a_different_character(self):
        with self.assertRaisesRegex(ValueError, "CH-02-V1 与上级角色不符"):
            extract("""## 人物
### CH-01 林夏
#### CH-02-V1 陈青｜校服
- 完整生图提示词：蓝白校服
""")
