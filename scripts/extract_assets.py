"""从资产卡提取可直接用于生图的原文。默认输出到 data/assets.json。"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from backend.services.asset_extraction import extract


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=ROOT / "doc-example/资产卡.md")
    parser.add_argument("-o", "--output", type=Path, default=ROOT / "data/assets.json")
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("输出路径不能与输入文件相同")
    try:
        result = extract(args.source.read_text(encoding="utf-8-sig"))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(result["counts"], len(result["assets"]), "->", args.output)


if __name__ == "__main__":
    main()
