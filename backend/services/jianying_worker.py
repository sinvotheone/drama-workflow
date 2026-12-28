"""Standalone entry point for the Jianying draft writer."""
import json
import os
from pathlib import Path
import re
import shutil
import sys
from datetime import datetime
from uuid import uuid4


def main():
    payload = json.load(sys.stdin)
    sys.path.insert(0, str(Path(os.environ["JY_SKILL_ROOT"]) / "scripts"))
    try:
        from jy_wrapper import JyProject
    except (ImportError, OSError) as exc:
        print(f"Unable to import Jianying tools: {exc}", file=sys.stderr)
        return 2

    directory = Path(payload["directory"])
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", payload["title"]).strip(" .")[:48]
    title = re.sub(r"\s+", " ", title).replace("..", "_")
    name = f"{title or '项目'}_{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:8]}"
    if not directory.is_dir() or (directory / name).exists():
        raise ValueError("Cannot create a new draft in this directory")
    draft = JyProject(name, drafts_root=str(directory), overwrite=False)
    draft_dir = Path(draft.draft_dir).resolve()
    try:
        for source in payload["paths"]:
            segment = draft.add_media_safe(source)
            if segment is None or segment.target_timerange.duration <= 0:
                raise ValueError(f"Could not add {Path(source).name}")
            media = Path(segment.material_instance.path).resolve()
            if not media.is_relative_to(draft_dir) or not media.is_file():
                raise ValueError(f"Could not copy {Path(source).name} into the draft")
        result = draft.save()
    except Exception:
        # Only remove the unique draft created by this invocation.
        if draft_dir == directory / name and not draft_dir.is_symlink():
            shutil.rmtree(draft_dir, ignore_errors=True)
        raise
    print(json.dumps({"path": result["draft_path"]}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
