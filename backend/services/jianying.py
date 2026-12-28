"""Run the bundled Jianying draft writer in a separate process."""
import json
import logging
import os
from pathlib import Path
import subprocess
import sys

logger = logging.getLogger(__name__)


class DraftError(Exception):
    pass


def create_draft(directory: Path, title: str, paths: list[Path]) -> Path:
    worker = Path(__file__).with_name("jianying_worker.py")
    try:
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(worker)],
            input=json.dumps({"directory": str(directory), "title": title, "paths": list(map(str, paths))}),
            capture_output=True, encoding="utf-8", errors="replace", timeout=900,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except subprocess.TimeoutExpired as exc:
        raise DraftError("生成剪映草稿超时，请检查草稿目录及磁盘空间") from exc
    except OSError as exc:
        raise DraftError("无法启动剪映草稿工具，请检查其 Python 环境") from exc

    if result.returncode:
        logger.error("Jianying draft worker failed: %s", result.stderr[-3000:])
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
