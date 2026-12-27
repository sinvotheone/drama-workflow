"""器灵统一视频协议 v1。只使用本账号获准且统一能力表已登记的模型。"""
import mimetypes
from urllib.parse import quote

import httpx

from backend.plugins import Capabilities, TaskResult, VideoModel, VideoPlugin
from backend.plugins.download import download_mp4
from backend.uploaders import UploadResult

MODES = {"reference": "参考生视频", "text": "文生视频",
         "first_frame": "首帧生视频", "first_last_frame": "首尾帧"}
HOSTED = {"qiling_image", "cb_r2"}


def model_info(name, raw):
    upload = raw.get("upload")
    if upload not in HOSTED | {"https"}:
        raise ValueError("未知素材上传协议")
    notice = "参考图片将上传至器灵素材接口。" if upload in HOSTED else "参考图片将通过设置中的 TOS 上传。"
    note = raw.get("note") or ""
    if raw.get("verified") is False:
        note = "渠道标记为未验证。" + note
    caps = Capabilities(
        modes=[key for key, label in MODES.items() if label in raw["modes"]],
        durations=raw["durations"], resolutions=raw["resolutions"] or ["auto"],
        aspect_ratios=raw["aspect_ratios"], max_images=raw["max_images"],
        max_videos=raw.get("max_videos", 0), max_audios=raw.get("max_audios", 0),
        max_total_references=raw.get("max_total_references"),
        max_audio_seconds=raw.get("max_audio_seconds"), prompt_max_chars=raw.get("prompt_max_chars"),
        audio_requires_image=bool(raw.get("audio_requires_image")), upload_notice=notice, note=note,
    )
    return VideoModel(id=name, name=name, capabilities=caps)


class Plugin(VideoPlugin):
    @property
    def root(self):
        url = httpx.URL(self.context.connection.base_url)
        if url.scheme != "https" or not url.host or url.query or url.fragment or url.userinfo:
            raise ValueError("请使用 HTTPS 网关地址")
        return str(url).rstrip("/").removesuffix("/v1")

    @property
    def auth(self):
        key = self.context.connection.api_key
        if not key:
            raise ValueError("请填写器灵密钥")
        return {"Authorization": "Bearer " + key}

    @property
    def headers(self):
        return {**self.auth, "X-Qiling-API-Version": "1"}

    def get_models(self):
        with httpx.Client(timeout=self.context.request_timeout) as client:
            allowed = client.get(self.root + "/v1/models", headers=self.auth).raise_for_status().json()["data"]
            table = client.get(self.root + "/api/unified-capabilities").raise_for_status().json()["video"]
        models, self.rules = [], {}
        for entry in allowed:
            name = entry.get("id")
            raw = table.get(name)
            if not isinstance(raw, dict) or name in self.rules:
                continue
            try:
                model = model_info(name, raw)
            except (KeyError, TypeError, ValueError):
                continue
            models.append(model)
            self.rules[name] = raw
        return models

    def validate_request(self, request, model):
        raw = self.rules[request.model]
        images = sum(ref.kind == "image" for ref in request.references)
        if raw.get("requires_image") and not images:
            raise ValueError("该型号必须附带图片")
        if request.model == "SD2.5-满血-YM-720P" and len(request.references) > 9 and request.duration < 5:
            raise ValueError("超过九项参考素材时至少需要 5 秒")
        if request.model == "SD2.6-Flash-JX-720P":
            if sum(ref.path.stat().st_size for ref in request.references) > 34 * 1024**2:
                raise ValueError("素材合计不得超过 34 MiB")
            if len(request.prompt.encode()) > 65535:
                raise ValueError("提示词超过 65535 字节")
        if any(raw["upload"] not in HOSTED or ref.kind != "image" for ref in request.references):
            if not self.context.uploaders.settings.public()["has_tos_keys"]:
                raise ValueError("请先在任务与上传中配置 TOS，或改用器灵图床型号")

    def upload_image(self, path):
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        with path.open("rb") as stream:
            response = httpx.post(self.root + "/qiling-reference-upload", headers=self.auth,
                                  files={"file": (path.name, stream, mime)}, timeout=self.context.request_timeout)
        body = response.raise_for_status().json()
        data = body.get("data")
        url = body.get("url") or (data.get("url") if isinstance(data, dict) else data)
        if not isinstance(url, str) or not url.startswith("https://") or not httpx.URL(url).host:
            raise ValueError("器灵未返回 HTTPS 素材地址")
        return UploadResult(url)

    def prepare_references(self, request):
        uploads = self.context.uploaders
        route = self.rules[request.model]["upload"]
        media = {}
        for ref in request.references:
            if route in HOSTED and ref.kind == "image":
                scope = "|".join((self.root, self.context.connection.api_key, route, ref.path.suffix.lower()))
                result = uploads.upload_custom("qiling-seedance", scope, ref.path, self.upload_image)
            else:
                result = uploads.upload("tos", ref.path)
            media.setdefault(ref.kind + "s", []).append(result.url)
        return media

    def submit(self, request, media):
        payload = dict(model=request.model, mode=MODES[request.mode], seconds=request.duration,
                       prompt=request.prompt, aspect_ratio=request.aspect_ratio, **media)
        if request.resolution.lower() != "auto":
            payload["resolution"] = request.resolution
        response = httpx.post(self.root + "/v1/videos", headers=self.headers, json=payload,
                              timeout=self.context.request_timeout)
        task = response.raise_for_status().json().get("id")
        if not isinstance(task, str) or not task.strip() or task in (".", ".."):
            raise ValueError("未返回任务 ID")
        return task

    def task_url(self, task):
        return self.root + "/v1/videos/" + quote(task, safe="")

    def query(self, task_id):
        response = httpx.get(self.task_url(task_id), headers=self.headers, timeout=self.context.request_timeout)
        body = response.raise_for_status().json()
        status = body["status"]
        if status == "failed":
            error = body.get("error")
            message = error.get("message") if isinstance(error, dict) else error
            text = str(message or "器灵生成失败").replace(self.context.connection.api_key, "***")
            return TaskResult(task_id=task_id, status="failed", error=text[:300])
        if status == "completed" and body.get("video_url"):
            return TaskResult(task_id=task_id, status="completed", result_url=body["video_url"], progress=100)
        if status not in ("queued", "in_progress", "processing", "completed"):
            raise ValueError("器灵返回未知状态")
        return TaskResult(task_id=task_id, status="queued" if status == "queued" else "running")

    def download(self, result, output_path):
        url = httpx.URL(self.root + "/").join(result.result_url)
        if url.scheme != "https" or url.userinfo:
            raise ValueError("视频地址无效")
        content = httpx.URL(self.task_url(result.task_id) + "/content")
        download_mp4(url, self.auth if url == content else {}, output_path, self.context.request_timeout)
