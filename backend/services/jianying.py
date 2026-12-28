"""Run the optional Jianying tools with their own Python environment."""
import json
import logging
import os
from pathlib import Path
import subprocess
import sys

from backend.config import ROOT

logger = logging.getLogger(__name__)


class DraftError(Exception):
    pass


def skill_root():
    override = os.environ.get("JY_SKILL_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    layouts = (".agents", ".agent", ".claude", ".codex", ".cursor", ".trae", ".opencode")
    candidates = [ROOT / "vendor" / "jianying-editor", ROOT.parent / "jianying-editor-skill"]
    candidates += [base / layout / "skills" / "jianying-editor"
                   for base in (ROOT, Path.home()) for layout in layouts]
    return next((root for root in candidates if (root / "scripts" / "jy_wrapper.py").is_file()), None)


def create_draft(directory: Path, title: str, paths: list[Path]) -> Path:
    root = skill_root()
    if not root or not (root / "scripts" / "jy_wrapper.py").is_file():
        raise DraftError("找不到剪映草稿工具，请安装 jianying-editor-skill 或设置 JY_SKILL_ROOT")
    python = root / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    worker = Path(__file__).with_name("jianying_worker.py")
    try:
        result = subprocess.run(
            [str(python) if python.is_file() else sys.executable, "-X", "utf8", "-B", str(worker)],
            input=json.dumps({"directory": str(directory), "title": title, "paths": list(map(str, paths))}),
            env={**os.environ, "JY_SKILL_ROOT": str(root), "JY_TARGET_APP": "jianying"},
            capture_output=True, encoding="utf-8", errors="replace", timeout=900,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except subprocess.TimeoutExpired as exc:
        raise DraftError("生成剪映草稿超时，请检查草稿目录及磁盘空间") from exc
    except OSError as exc:
        raise DraftError("无法启动剪映草稿工具，请检查其 Python 环境") from exc

    if result.returncode:
        logger.error("Jianying draft worker failed: %s", result.stderr[-3000:])
        if result.returncode == 2:
            raise DraftError("剪映草稿工具依赖不完整，请检查 jianying-editor-skill 的 Python 环境")
        raise DraftError("生成剪映草稿失败，请检查视频文件和草稿目录，并查看本地服务日志")
    try:
        output = Path(json.loads(result.stdout.splitlines()[-1])["path"]).resolve()
        if output.parent != directory or not any(
            (output / name).is_file() for name in ("draft_info.json", "draft_content.json")
        ):
            raise ValueError("Draft missing")
    except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
        raise DraftError("草稿工具未返回有效的剪映草稿") from exc
    return output
