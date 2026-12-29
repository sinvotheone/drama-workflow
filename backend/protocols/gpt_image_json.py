from base64 import b64decode, b64encode
from urllib.parse import urlsplit, urlunsplit

import httpx

from .base import Connection, ImageParams, ImageProtocol

# Width and height by resolution, in 1K, 2K, 4K order.
SIZES = {
    "1:1": ("1024x1024", "1536x1536", "2048x2048"),
    "16:9": ("1536x864", "2560x1440", "3840x2160"),
    "9:16": ("864x1536", "1440x2560", "2160x3840"),
    "4:3": ("1152x864", "2048x1536", "3072x2304"),
    "3:4": ("864x1152", "1536x2048", "2304x3072"),
    "3:2": ("1152x768", "2304x1536", "3456x2304"),
    "2:3": ("768x1152", "1536x2304", "2304x3456"),
    "21:9": ("1536x640", "3072x1280", "3840x1600"),
    "9:21": ("640x1536", "1280x3072", "1600x3840"),
    "3.06:1": ("1568x512", "2450x800", "3136x1024"),
}


class GPTImageJsonProtocol(ImageProtocol):
    id = "gpt_image_json"
    name = "GPT Image JSON"

    def build_request(self, connection: Connection, params: ImageParams) -> httpx.Request:
        parts = urlsplit(connection.base_url)
        path = parts.path.rstrip("/")
        if not path.endswith("/v1"):
            path += "/v1"
        url = urlunsplit(parts._replace(path=path + "/images/generations"))
        tier = {"1K": 0, "2K": 1, "4K": 2}.get(params.resolution, 1)
        payload = {
            "model": params.model,
            "prompt": params.prompt,
            "n": params.n,
            "size": SIZES.get(params.aspect_ratio, SIZES["16:9"])[tier],
        }
        if params.reference_images:
            payload["image"] = [
                f"data:{mime};base64,{b64encode(data).decode('ascii')}"
                for mime, data in params.reference_images
            ]
        headers = {"Authorization": f"Bearer {connection.api_key}"} if connection.api_key else {}
        return httpx.Request("POST", url, headers=headers, json=payload)

    def parse_response(self, response: httpx.Response) -> tuple[bytes | str, ...]:
        results: list[bytes | str] = []
        try:
            items = response.json()["data"]
        except (ValueError, KeyError, TypeError):
            items = None
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                encoded = item.get("b64_json")
                if isinstance(encoded, str) and encoded:
                    try:
                        content = b64decode(encoded.split(",", 1)[-1], validate=True)
                    except ValueError:
                        content = b""
                    if content:
                        results.append(content)
                        continue
                url = item.get("url")
                if isinstance(url, str) and url:
                    results.append(url)
        if not results:
            raise ValueError("渠道未返回有效的图片数据，请检查模型和协议")
        return tuple(results)
