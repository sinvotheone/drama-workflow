"""Tianyue v3 reference video adapter."""
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

import httpx
from PIL import Image

from backend.plugins.base import Capabilities, TaskResult, VideoModel, VideoPlugin, VideoRequest
from backend.services.image_requests import download_request

CATALOG = "http://model.tianyue.xyz:1530/get_model/video_w"
UPLOAD = "https://imageproxy.zhongzhuan.chat/api/upload"
DEFAULT_RESOLUTION = "auto"


def options(items):
    for item in items or []:
        if isinstance(item, dict):
            value = str(item.get("value") or "").strip()
            label = str(item.get("label") or value)
        else:
            value = label = str(item).strip()
        if value:
            yield value, label


def parse_catalog(body):
    modes = {value for value, _ in options(body.get("mode"))}
    if "参考图模式" not in modes:
        raise ValueError("模型目录未提供参考图模式")
    groups = list((body.get("models_group") or {}).values()) + [body.get("models")]
    caps = Capabilities(
        modes=("reference",), durations=[int(v) for v, _ in options(body["duration"])],
        aspect_ratios=[v for v, _ in options(body["ratio"])],
        resolutions=[v for v, _ in options(body.get("resolution"))] or [DEFAULT_RESOLUTION],
        max_images=128,  # Local safety bound. The directory does not publish a reference limit.
    )
    models = {}
    for group in groups:
        for key, name in options(group):
            models.setdefault(key, VideoModel(id=key, name=name, capabilities=caps))
    if not models:
        raise ValueError("模型目录为空")
    return list(models.values())


class Tianyue(VideoPlugin):
    @property
    def endpoint(self):
        base = self.context.connection.base_url.rstrip("/")
        return (base if base.endswith("/v1") else base + "/v1") + "/videos"

    @property
    def headers(self):
        key = self.context.connection.api_key
        if not key:
            raise ValueError("未设置渠道密钥")
        return {"Authorization": f"Bearer {key}", "Accept": "application/json"}

    def get_models(self):
        response = httpx.get(CATALOG, timeout=20)
        response.raise_for_status()
        return parse_catalog(response.json())

    def prepare_references(self, request: VideoRequest) -> dict:
        urls = []
        for idx, ref in enumerate(request.references, 1):
            if ref.kind != "image":
                raise ValueError("仅支持图片")
            with Image.open(ref.path) as image:
                image.thumbnail((2048, 2048))
                buf = BytesIO()
                image.convert("RGB").save(buf, "JPEG", quality=93)
            response = httpx.post(UPLOAD, files={"file": (f"image-{idx}.jpg", buf.getvalue(), "image/jpeg")},
                                  timeout=180)
            response.raise_for_status()
            data = response.json()
            nested = data.get("data") or {}
            url = data.get("url") or nested.get("download_url") or nested.get("url")
            if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                raise ValueError("图床未返回图片地址")
            urls.append(url)
        return {"image_urls": urls}

    def submit(self, request: VideoRequest, media: dict) -> str:
        payload = dict(model=request.model, mode="参考图模式", prompt=request.prompt, duration=request.duration,
                       video_duration=request.duration, aspect_ratio=request.aspect_ratio, **media)
        if request.resolution != DEFAULT_RESOLUTION:
            payload["resolution"] = request.resolution
        response = httpx.post(self.endpoint, json=payload, headers=self.headers, timeout=600)
        response.raise_for_status()
        body = response.json()
        task_id = str(body.get("id") or body.get("task_id") or "").strip()
        if not task_id or task_id in (".", ".."):
            raise ValueError("未返回有效任务号")
        return task_id

    def query(self, task_id: str) -> TaskResult:
        response = httpx.get(self.endpoint + "/" + quote(task_id, safe=""), headers=self.headers, timeout=45)
        response.raise_for_status()
        body = response.json()
        if isinstance(body.get("data"), dict) and body["data"].get("status"):
            body = body["data"]
        status = str(body.get("status", "")).strip().lower()
        if status in ("failed", "failure", "cancelled", "canceled", "error"):
            reason = body.get("fail_reason") or body.get("error") or body.get("message")
            if isinstance(reason, dict):
                reason = reason.get("message") or reason.get("code")
            text = str(reason or "渠道生成失败").replace(self.context.connection.api_key, "***")
            return TaskResult(task_id=task_id, status="failed", error=text[:300])
        if status in ("completed", "succeeded", "success"):
            url = next((body[k] for k in ("video_url", "url", "download_url", "result_url")
                        if str(body.get(k, "")).startswith(("https://", "http://"))), None)
            return TaskResult(task_id=task_id, status="completed", result_url=url, progress=100)
        return TaskResult(task_id=task_id, status="queued" if status in ("queued", "pending") else "running")

    def download(self, result: TaskResult, output_path: Path) -> None:
        content = self.endpoint + "/" + quote(result.task_id, safe="") + "/content"
        if result.result_url and result.result_url != content:
            try:
                self._stream(result.result_url, {}, output_path)
                return
            except (httpx.HTTPError, httpx.InvalidURL, ValueError, OSError):
                pass
        self._stream(content, self.headers, output_path)

    @staticmethod
    def _stream(url, auth, path):
        target = httpx.URL(url)
        for hop in range(5):
            request = (httpx.Request("GET", target, headers=auth) if auth and hop == 0
                       else download_request(target))
            with httpx.Client(timeout=600, trust_env=False) as client:
                response = client.send(request, stream=True)
                try:
                    if response.has_redirect_location:
                        target = target.join(response.headers["location"])
                        continue
                    response.raise_for_status()
                    with path.open("wb") as stream:
                        for block in response.iter_bytes(256 * 1024):
                            if stream.tell() == 0 and block[4:8] != b"ftyp":
                                raise ValueError("响应不是 MP4 视频")
                            stream.write(block)
                        if stream.tell() < 16:
                            raise ValueError("视频内容为空")
                    return
                finally:
                    response.close()
        raise ValueError("视频重定向次数过多")
