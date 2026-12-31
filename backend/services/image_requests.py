import asyncio
import ipaddress
import logging
import re
import socket
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from io import BytesIO
from itertools import count
from pathlib import Path
from threading import Lock

import httpx
from PIL import Image

from backend.db.database import connect
from backend.db.model_channels import get_connection_settings
from backend.protocols.base import Connection, ImageParams, ImageProtocol
from backend.protocols.registry import IMAGE_PROTOCOLS
from backend.services.app_logging import get_logger


logger = get_logger(__name__)


def image_channel(db: sqlite3.Connection, channel_id: int) -> tuple[ImageProtocol, Connection]:
    """返回协议和url key"""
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


# SQLite permits one writer. Queue only short status transactions, never network or file I/O.
_image_write = Lock()
MAX_CONCURRENCY = 128
MAX_BYTES = 32 * 1024 * 1024
MAX_IMAGE_RESPONSE_BYTES = 128 * 1024 * 1024
MAX_REFERENCE_BYTES = 16 * 1024 * 1024
IMAGE_MIME = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


IMAGE_FOLDERS = {"scene": "scenes", "character": "characters", "prop": "props"}


def checked_image_directory(folder: Path, *parts: str) -> Path:
    path = folder.joinpath(*parts)
    if path.resolve() != folder.resolve().joinpath(*parts):
        raise ValueError("项目图片目录异常")
    return path


def reference_path(folder: Path, relative: str, directory: str | None = None) -> Path:
    parts = Path(relative).parts
    valid = (
        (len(parts) == 2 and parts[0] in ("images", "references"))
        or (len(parts) == 3 and parts[0] == "images" and parts[1] in IMAGE_FOLDERS.values())
    )
    if not valid or (directory and parts[0] != directory) or parts[-1] == "..":
        raise ValueError("参考图片路径无效")
    parent = checked_image_directory(folder, *parts[:-1])
    path = parent / parts[-1]
    if path.is_symlink() or path.resolve().parent != parent.resolve() or not path.is_file():
        raise ValueError("参考图片文件不存在或不可读取")
    return path


def validate_reference(content: bytes | bytearray) -> str:
    try:
        with Image.open(BytesIO(content), formats=tuple(IMAGE_MIME)) as image:
            if image.width * image.height > 32_000_000:
                raise ValueError("参考图片尺寸过大")
            image.verify()
            return IMAGE_MIME[image.format]
    except (Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValueError("参考图片损坏或格式不支持") from exc


def read_references(folder: Path, paths: tuple[str, ...]) -> tuple[tuple[str, bytes], ...]:
    remaining = MAX_REFERENCE_BYTES
    result = []
    for relative in paths:
        try:
            with reference_path(folder, relative).open("rb") as stream:
                content = stream.read(remaining + 1)
        except OSError as exc:
            raise ValueError("参考图片文件不存在或不可读取") from exc
        if len(content) > remaining:
            raise ValueError("参考图片总大小不能超过 16 MB")
        remaining -= len(content)
        result.append((validate_reference(content), content))
    return tuple(result)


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


def download(url: str, timeout: float) -> bytes:
    target = httpx.URL(url)
    for _ in range(4):
        request = download_request(target)
        # Do not reuse a TLS connection for another hostname sharing the same IP.
        with httpx.Client(timeout=timeout, trust_env=False) as client:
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


def image_stem(name: str, variant: str | None, code: str) -> str:
    label = "_".join(part for part in (name, variant) if part)
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f｜]+', "_", label)
    label = re.sub(r"\s*_\s*", "_", label)[:60].strip(" ._")
    return f"{label}_{code}" if label else code


def save_image(folder: Path, asset_type: str, stem: str, version: int, content: bytes) -> str:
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
    category = IMAGE_FOLDERS[asset_type]
    checked_image_directory(folder, "images", category).mkdir(exist_ok=True)
    for number in count(version):
        path = Path("images", category) / f"{stem}_{number:03d}.{suffix}"
        destination = folder / path
        try:
            stream = destination.open("xb")
        except FileExistsError:
            continue
        try:
            with stream:
                stream.write(content)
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
                         jobs: list[tuple[int, int, ImageParams, tuple[str, ...]]], queue: ChannelQueue, concurrency: int, timeout: int):
    async with queue.condition:
        queue.limit = concurrency
        queue.condition.notify_all()
    capacity = min(len(jobs), MAX_CONCURRENCY)
    limits = httpx.Limits(max_connections=capacity, max_keepalive_connections=min(capacity, 20))
    with (ThreadPoolExecutor(max_workers=capacity, thread_name_prefix="image") as executor,
          httpx.Client(timeout=timeout, trust_env=False, limits=limits) as client):
        await asyncio.gather(*(queue.run(executor, generate_one, database, folder, protocol, connection,
                                         client, task, asset_id, params, refs) for task, asset_id, params, refs in jobs))


def generate_one(database: Path, folder: Path, protocol: ImageProtocol, connection: Connection,
                 client: httpx.Client, task: int, asset_id: int, params: ImageParams, refs: tuple[str, ...]):
    with connect(database) as db:
        with _image_write, db:
            if not db.execute("UPDATE image_tasks SET status='generating' WHERE id=? AND status='queued'",
                              (task,)).rowcount:
                return
            claimed = db.execute("""
                UPDATE assets SET status = 'generating', updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND status = 'queued'
                RETURNING name, variant, asset_code, asset_type, project_id
            """, (asset_id,)).fetchone()
            if claimed is None:
                db.execute("UPDATE image_tasks SET status='cancelled' WHERE id=?", (task,))
                return
        paths: list[str] = []
        error = None
        failure = None
        try:
            if refs:
                params = replace(params, reference_images=read_references(folder, refs))
            request = protocol.build_request(connection, params)
            response_limit = min(MAX_BYTES * 2 * params.n, MAX_IMAGE_RESPONSE_BYTES)
            results = protocol.parse_response(read_response(client, request, response_limit))
            version = db.execute("SELECT count(*) + 1 FROM asset_images WHERE asset_id = ?",
                                 (asset_id,)).fetchone()[0]
            stem = image_stem(claimed["name"], claimed["variant"], claimed["asset_code"])
            for result in results[:params.n]:
                try:
                    content = result if isinstance(result, bytes) else download(result, client.timeout.read)
                    paths.append(save_image(folder, claimed["asset_type"], stem, version + len(paths), content))
                except (httpx.HTTPError, OSError, ValueError):
                    if params.n == 1:
                        raise
            if len(paths) < params.n:
                error = f"请求生成 {params.n} 张，仅保存 {len(paths)} 张。请核对渠道响应和计费记录后再重试"
        except Exception as exc:
            failure = exc
            if isinstance(exc, httpx.HTTPStatusError):
                error = f"渠道或图片下载请求失败（HTTP {exc.response.status_code}）"
            elif isinstance(exc, httpx.TimeoutException):
                error = "请求超时，请先核对渠道记录，避免重复计费"
            elif isinstance(exc, (httpx.HTTPError, socket.gaierror)):
                error = "无法连接渠道或图片下载地址"
            elif isinstance(exc, OSError):
                error = "保存图片失败，请检查项目目录和磁盘空间"
            elif isinstance(exc, ValueError):
                error = str(exc) if type(exc) is ValueError else "图片响应无效"
            else:
                error = "图片处理失败，请检查渠道配置和响应格式"
        if error:
            detail = "图片响应无效" if isinstance(failure, ValueError) else error
            logger.log(logging.ERROR if failure else logging.WARNING,
                       "Image task failed task_id=%s project_id=%s asset_id=%s detail=%s",
                       task, claimed["project_id"], asset_id, detail, exc_info=failure)
        path = paths[-1] if paths else None
        with _image_write, db:
            db.execute("UPDATE image_tasks SET status=?,error=?,image_path=? WHERE id=?",
                       ("failed" if error else "completed", error, path, task))
            db.executemany("INSERT INTO asset_images (asset_id, image_path, prompt) VALUES (?, ?, ?)",
                           [(asset_id, image, params.prompt) for image in paths])
            db.execute("""
                UPDATE assets SET status = ?, generation_error = ?, image_path = COALESCE(?, image_path),
                                  updated_at = CURRENT_TIMESTAMP WHERE id = ?
            """, ("failed" if error else "completed", error, path, asset_id))
