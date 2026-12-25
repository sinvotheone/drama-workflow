import json
import re
from urllib.parse import urlsplit, urlunsplit

import httpx

from backend.schemas.model_channels import ProbeResult

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
VERSION_SEGMENT = re.compile(r"v\d+[a-z0-9.-]*", re.IGNORECASE)


def _append_path(base_url: str, suffix: str) -> str:
    parts = urlsplit(base_url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/") + suffix, parts.query, ""))


def _probe(client: httpx.Client, base_url: str, headers: dict[str, str]) -> ProbeResult:
    status = None
    try:
        with client.stream("GET", _append_path(base_url, "/models"), headers=headers) as response:
            status = response.status_code
            if not response.is_success:
                if status in (401, 403):
                    error = "模型接口拒绝访问，请检查密钥或权限"
                else:
                    error = "模型接口返回错误，请检查 Base URL"
                return ProbeResult(reachable=True, status_code=status, error=error)

            body = bytearray()
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                    return ProbeResult(reachable=True, status_code=status, error="模型列表响应过大，无法验证 JSON")
                body.extend(chunk)
            try:
                payload = json.loads(body)
            except (ValueError, UnicodeError, RecursionError):
                payload = None

            if not isinstance(payload, (dict, list)):
                return ProbeResult(reachable=True, status_code=status, error="响应不是 JSON 对象或数组，请检查 Base URL")
            return ProbeResult(reachable=True, ok=True, status_code=status)
    except httpx.TimeoutException:
        error = "读取模型接口响应超时" if status is not None else "请求超时，未收到响应"
    except (httpx.RequestError, httpx.InvalidURL, UnicodeError, ValueError):
        error = "无法读取模型接口响应" if status is not None else "未收到 HTTP 响应，请检查 Base URL 和网络连接"
    return ProbeResult(reachable=status is not None, status_code=status, error=error)


def probe_models_endpoint(base_url: str, api_key: str) -> ProbeResult:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        result = _probe(client, base_url, headers)
        status = result.status_code
        can_try_v1 = status is not None and (status == 404 or 200 <= status < 300)
        has_version = any(VERSION_SEGMENT.fullmatch(segment) for segment in urlsplit(base_url).path.split("/"))
        if not result.ok and can_try_v1 and not has_version:
            suggested_base = _append_path(base_url, "/v1")
            fallback = _probe(client, suggested_base, headers)
            if fallback.ok:
                return fallback.model_copy(update={"suggested_base_url": suggested_base})
        return result
