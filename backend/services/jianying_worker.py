"""Write an editable Jianying draft using the bundled draft library."""
import json
from datetime import datetime
from pathlib import Path
import re
import shutil
import sys
import time
from uuid import uuid4

import av


def add_clips(directory, name, sources):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "vendor" / "jianying-editor"))
    from pyJianYingDraft import DraftFolder, TrackType, VideoMaterial, VideoSegment, trange

    draft_dir = directory / name
    # Build in a unique staging directory and publish only the complete draft.
    staging = directory / f".drama-{uuid4().hex}"
    staging.mkdir()
    try:
        script = None
        position = 0
        total_size = 0
        for index, source in enumerate(sources, 1):
            with av.open(str(source), format="mov", options={"protocol_whitelist": "file"}) as video:
                if not video.streams.video:
                    raise ValueError(f"No video stream: {source.name}")
                stream = video.streams.video[0]
                width, height = stream.width, stream.height
                duration = (round(stream.duration * stream.time_base * av.time_base)
                            if stream.duration and stream.time_base else video.duration)
                if not width or not height or not duration or duration <= 0:
                    raise ValueError(f"Unable to read video dimensions or duration: {source.name}")
                if script is None:
                    script = DraftFolder(str(staging)).create_draft(name, width, height)
                    script.add_track(TrackType.video, "VideoTrack")
                    materials = staging / name / "materials"
                    materials.mkdir()
                    frame = next(video.decode(stream), None)
                    if frame is not None:
                        cover = frame.to_image()
                        cover.thumbnail((640, 640))
                        cover.save(staging / name / "draft_cover.jpg")
            filename = f"{index:04d}.mp4"
            copy = materials / filename
            shutil.copyfile(source, copy)
            total_size += copy.stat().st_size
            material = VideoMaterial(str(draft_dir / "materials" / filename), source.name,
                                     video_info=(width, height, duration))
            script.add_segment(VideoSegment(material, trange(position, duration)), "VideoTrack")
            position += duration

        if script is None:
            raise ValueError("No clips selected")
        script.save()
        metadata_file = staging / name / "draft_meta_info.json"
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
        now = time.time_ns() // 1000
        metadata.update(
            draft_name=name, draft_id=str(uuid4()).upper(), draft_fold_path=draft_dir.as_posix(),
            draft_root_path=directory.as_posix(), tm_duration=position, tm_draft_create=now,
            tm_draft_modified=now, draft_timeline_materials_size_=total_size,
            draft_cover="draft_cover.jpg" if (staging / name / "draft_cover.jpg").is_file() else "",
        )
        metadata_file.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        if draft_dir.exists():
            raise FileExistsError(draft_dir)
        (staging / name).rename(draft_dir)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return draft_dir


def main():
    payload = json.load(sys.stdin)
    directory = Path(payload["directory"]).resolve(strict=True)
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", payload["title"]).strip(" .")[:48]
    title = re.sub(r"\s+", " ", title).replace("..", "_")
    name = f"{title or '项目'}_{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:8]}"
    path = add_clips(directory, name, [Path(source) for source in payload["paths"]])
    print(json.dumps({"path": str(path)}), flush=True)


if __name__ == "__main__":
    main()
