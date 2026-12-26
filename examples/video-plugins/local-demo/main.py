"""离线示例。只验证模型读取、参考项顺序和接口约定。"""
from pathlib import Path

from backend.plugins import Capabilities, TaskResult, VideoModel, VideoPlugin, VideoRequest


class Plugin(VideoPlugin):
    def get_models(self) -> list[VideoModel]:
        return [
            VideoModel(id="demo-reference", name="参考图演示", capabilities=Capabilities(
                modes=("text", "reference"), durations=(5, 10, 15), resolutions=("720p",),
                aspect_ratios=("16:9", "9:16"), max_images=3,
            )),
            VideoModel(id="demo-text", name="纯文本演示", capabilities=Capabilities(
                modes=("text",), durations=(5,), resolutions=("480p",), aspect_ratios=("16:9",),
            )),
        ]

    def prepare_references(self, request: VideoRequest) -> dict:
        return {"files": [r.path.name for r in request.references]}

    def submit(self, request: VideoRequest, media: dict) -> str:
        raise NotImplementedError("演示插件不提交任务")

    def query(self, task_id: str) -> TaskResult:
        return TaskResult(task_id=task_id, status="failed", error="演示插件没有远程任务")

    def download(self, result: TaskResult, output_path: Path) -> None:
        raise NotImplementedError("演示插件无成片")
