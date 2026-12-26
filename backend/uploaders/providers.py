from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import httpx
from PIL import Image

from backend.services.runtime import RuntimeSettings

UPLOAD = "https://imageproxy.zhongzhuan.chat/api/upload"


@dataclass(frozen=True)
class UploadResult:
    url: str = field(repr=False)
    object_key: str | None = None
    expires_at: int | None = None


class Provider(Protocol):
    def scope(self, settings: RuntimeSettings) -> str: ...
    def upload(self, path: Path, settings: RuntimeSettings, object_key: str | None) -> UploadResult: ...


class TianyueHost:
    def scope(self, settings):
        return UPLOAD + "|jpeg-2048-q93"

    def upload(self, path, settings, object_key):
        with Image.open(path) as image:
            image.thumbnail((2048, 2048))
            buf = BytesIO()
            image.convert("RGB").save(buf, "JPEG", quality=93)
        response = httpx.post(UPLOAD, files={"file": ("image.jpg", buf.getvalue(), "image/jpeg")},
                              timeout=settings.request_timeout)
        response.raise_for_status()
        data = response.json()
        nested = data.get("data") or {}
        url = data.get("url") or nested.get("download_url") or nested.get("url")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            raise ValueError("图床未返回图片地址")
        return UploadResult(url, data.get("fileName") or nested.get("fileName"))


class TosHost:
    def scope(self, settings):
        if not settings.access_key or not settings.secret_key or not settings.tos_bucket:
            raise ValueError("请先在设置中配置 TOS")
        return "|".join((settings.tos_endpoint, settings.tos_region, settings.tos_bucket,
                         settings.access_key.get_secret_value(), settings.secret_key.get_secret_value()))

    def upload(self, path, settings, object_key):
        import tos

        endpoint = settings.tos_endpoint.removeprefix("https://").rstrip("/")
        client = tos.TosClientV2(settings.access_key.get_secret_value(), settings.secret_key.get_secret_value(),
                                 "https://" + endpoint, settings.tos_region, request_timeout=settings.request_timeout,
                                 socket_timeout=settings.request_timeout)
        try:
            if object_key:
                try:
                    client.head_object(settings.tos_bucket, object_key)
                except tos.exceptions.TosServerError as exc:
                    if exc.status_code != 404:
                        raise
                    object_key = None
            if not object_key:
                object_key = f"drama-workflow/{uuid4().hex}{path.suffix.lower()}"
                with path.open("rb") as stream:
                    client.put_object(settings.tos_bucket, object_key, content=stream)
            signed = client.pre_signed_url(tos.HttpMethodType.Http_Method_Get, bucket=settings.tos_bucket,
                                           key=object_key, expires=settings.tos_expires)
            return UploadResult(signed.signed_url, object_key)
        finally:
            client.close()
