"""视频插件模板 · 接口版本 1

将本文件复制到新插件目录，改名为 main.py。
同目录创建 manifest.json，内容如下，id 需要在本机唯一。

{
  "id": "my-video",
  "name": "我的视频渠道",
  "type": "video",
  "version": "1.0.0",
  "api_version": 1,
  "entry": "main.py"
}

在设置中重新扫描并启用，即可测试模型列表。
下面的任务和下载方法是离线占位实现，请按服务商文档替换。
"""

from pathlib import Path

from backend.plugins import Capabilities, TaskResult, VideoModel, VideoPlugin, VideoRequest


class Plugin(VideoPlugin):
    def get_models(self) -> list[VideoModel]:
        # 也可访问服务商的模型目录，再将每个模型转换成 VideoModel。
        # 网关和密钥由 self.context.connection 提供，勿在源码中写入密钥。
        return [
            VideoModel(
                id="example-model",
                name="示例视频模型",
                capabilities=Capabilities(
                    modes=("text", "reference"),
                    durations=(5, 10, 15),
                    resolutions=("720p", "1080p"),
                    aspect_ratios=("16:9", "9:16"),
                    max_images=3,
                ),
            )
        ]

    def prepare_references(self, request: VideoRequest) -> dict:
        # 按原顺序上传图片，让 @图片1 始终对应第一项。
        # 请替换为实际上传逻辑，不要将渠道密钥发送给第三方图床。
        if request.references:
            raise NotImplementedError("请实现参考素材上传")
        return {}

    def submit(self, request: VideoRequest, media: dict) -> str:
        # 组装请求并返回服务商任务 ID。超时后先核对记录，避免重复提交。
        payload = {
            "model": request.model,
            "prompt": request.prompt,
            "duration": request.duration,
            "resolution": request.resolution,
            "aspect_ratio": request.aspect_ratio,
            **media,
        }
        raise NotImplementedError("请实现视频提交")

    def query(self, task_id: str) -> TaskResult:
        # 每次只查询一次，轮询间隔交给主程序。
        # 成功时返回 completed 和 result_url，失败时填写 error。
        return TaskResult(task_id=task_id, status="failed", error="请实现状态查询")

    def download(self, result: TaskResult, output_path: Path) -> None:
        # 将成片写入 output_path，下载失败应抛出异常。
        raise NotImplementedError("请实现视频下载")
