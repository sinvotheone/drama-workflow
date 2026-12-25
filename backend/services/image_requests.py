import asyncio
import ipaddress
import socket
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
from PIL import Image

from backend.db.database import connect
from backend.db.model_channels import get_connection_settings
from backend.protocols.base import Connection, ImageParams, ImageProtocol
from backend.protocols.registry import IMAGE_PROTOCOLS


def image_channel(db: sqlite3.Connection, channel_id: int) -> tuple[ImageProtocol, Connection]:
    channel = get_connection_settings(db, channel_id)
    if channel is None or channel["kind"] != "image":
        raise ValueError("请选择图片渠道")
    protocol = IMAGE_PROTOCOLS.get(channel["protocol_id"])
    if protocol is None:
        raise ValueError("该渠道的图片请求协议不可用")
    connection = Connection(channel["base_url"], channel["api_key"])
    return protocol, connection


def build_image_request(db: sqlite3.Connection, channel_id: int, params: ImageParams) -> httpx.Request:
    protocol, connection = image_channel(db, channel_id)
    return protocol.build_request(connection, params)


MAX_CONCURRENCY = 128
MAX_BYTES = 32 * 1024 * 1024


def read_response(client: httpx.Client, request: httpx.Request, limit: int) -> httpx.Response:
    response = client.send(request, stream=True)
    try:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_bytes(65536):
            body.extend(chunk)
            if len(body) > limit:
                raise ValueError("图片响应过大")
        return httpx.Response(response.status_code, content=bytes(body))
    finally:
        response.close()


def download(url: str) -> bytes:
    target = httpx.URL(url)
    for _ in range(4):
        request = download_request(target)
        # Do not reuse a TLS connection for another hostname sharing the same IP.
        with httpx.Client(timeout=120, trust_env=False) as client:
            try:
                return read_response(client, request, MAX_BYTES).content
            except httpx.HTTPStatusError as exc:
                if not exc.response.has_redirect_location:
                    raise
                target = target.join(exc.response.headers["location"])
    raise ValueError("图片下载重定向次数过多")


def download_request(target: httpx.URL) -> httpx.Request:
    if target.scheme not in ("http", "https") or not target.host or target.userinfo:
        raise ValueError("无效的图片地址")
    addresses = socket.getaddrinfo(target.host, target.port or 443, type=socket.SOCK_STREAM)
    ip = ipaddress.ip_address(addresses[0][4][0])
    if not ip.is_global or ip.is_multicast:
        raise ValueError("图片下载地址必须是公网地址")
    # Pin the checked address while preserving TLS hostname verification. No channel credentials.
    return httpx.Request("GET", target.copy_with(host=str(ip)),
                         headers={"Host": target.netloc.decode()},
                         extensions={"sni_hostname": target.raw_host.decode()})


def save_image(folder: Path, asset_id: int, content: bytes) -> str:
    if len(content) > MAX_BYTES:
        raise ValueError("图片超过 32 MB")
    try:
        with Image.open(BytesIO(content), formats=("PNG", "JPEG", "WEBP")) as image:
            if image.width * image.height > 32_000_000:
                raise ValueError("图片尺寸过大")
            image.load()
            suffix = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}[image.format]
    except (Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValueError("返回的图片损坏或格式不支持") from exc
    path = Path("images") / f"{asset_id}-{uuid4().hex}.{suffix}"
    destination = folder / path
    try:
        destination.write_bytes(content)
    except OSError:
        destination.unlink(missing_ok=True)
        raise
    return path.as_posix()


class ChannelQueue:
    """One shared limit per channel. Lowering it lets in-flight requests finish."""

    def __init__(self):
        self.limit = 1
        self.active = 0
        self.condition = asyncio.Condition()

    async def run(self, executor: ThreadPoolExecutor, operation, *args):
        async with self.condition:
            await self.condition.wait_for(lambda: self.active < self.limit)
            self.active += 1
        try:
            await asyncio.get_running_loop().run_in_executor(executor, operation, *args)
        finally:
            async with self.condition:
                self.active -= 1
                self.condition.notify(1)


async def generate_batch(database: Path, folder: Path, protocol: ImageProtocol, connection: Connection,
                         jobs: list[tuple[int, ImageParams]], queue: ChannelQueue, concurrency: int):
    async with queue.condition:
        queue.limit = concurrency
        queue.condition.notify_all()
    capacity = min(len(jobs), MAX_CONCURRENCY)
    limits = httpx.Limits(max_connections=capacity, max_keepalive_connections=min(capacity, 20))
    with (ThreadPoolExecutor(max_workers=capacity, thread_name_prefix="image") as executor,
          httpx.Client(timeout=600, trust_env=False, limits=limits) as client):
        await asyncio.gather(*(queue.run(executor, generate_one, database, folder, protocol, connection,
                                         client, asset_id, params) for asset_id, params in jobs))


def generate_one(database: Path, folder: Path, protocol: ImageProtocol, connection: Connection,
                 client: httpx.Client, asset_id: int, params: ImageParams):
    with connect(database) as db:
        with db:
            claimed = db.execute("""
                UPDATE assets SET status = 'generating', updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND status = 'queued'
            """, (asset_id,))
        if not claimed.rowcount:
            return
        path = error = None
        try:
            request = protocol.build_request(connection, params)
            result = protocol.parse_response(read_response(client, request, MAX_BYTES * 2))
            content = result if isinstance(result, bytes) else download(result)
            path = save_image(folder, asset_id, content)
        except httpx.HTTPStatusError as exc:
            error = f"渠道或图片下载请求失败（HTTP {exc.response.status_code}）"
        except httpx.TimeoutException:
            error = "请求超时，请先核对渠道记录，避免重复计费"
        except (httpx.HTTPError, socket.gaierror):
            error = "无法连接渠道或图片下载地址"
        except OSError:
            error = "保存图片失败，请检查项目目录和磁盘空间"
        except ValueError as exc:
            error = str(exc) if type(exc) is ValueError else "图片响应无效"
        except Exception:
            error = "图片处理失败，请检查渠道配置和响应格式"
        with db:
            if path:
                db.execute("INSERT INTO asset_images (asset_id, image_path, prompt) VALUES (?, ?, ?)",
                           (asset_id, path, params.prompt))
            db.execute("""
                UPDATE assets SET status = ?, generation_error = ?, image_path = COALESCE(?, image_path),
                                  updated_at = CURRENT_TIMESTAMP WHERE id = ?
            """, ("failed" if error else "completed", error, path, asset_id))
