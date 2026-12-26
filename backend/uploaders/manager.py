import hashlib
import time
from concurrent.futures import Future
from pathlib import Path
from threading import Lock

from backend.db.database import connect
from backend.services.runtime import RuntimeSettings
from .expiry import expires_at
from .providers import Provider, TianyueHost, TosHost, UploadResult


class UploadManager:
    def __init__(self, database: Path, settings: RuntimeSettings):
        self.database = database
        self.settings = settings
        self.providers: dict[str, Provider] = {"tianyue": TianyueHost(), "tos": TosHost()}
        self.lock = Lock()
        self.pending: dict[tuple, Future] = {}

    def configure(self, settings):
        with self.lock:
            self.settings = settings

    def upload(self, provider: str, path: Path) -> UploadResult:
        path = Path(path)
        adapter = self.providers[provider]
        settings = self.settings
        scope = adapter.scope(settings)
        if provider == "tos":
            scope += "|" + path.suffix.lower()
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        key = (provider, hashlib.sha256(scope.encode()).hexdigest(), digest)
        with self.lock:
            future = self.pending.get(key)
            owner = future is None
            if owner:
                future = self.pending[key] = Future()
        if not owner:
            return future.result()
        try:
            result = self._resolve(key, adapter, path, settings)
            future.set_result(result)
            return result
        except BaseException as exc:
            future.set_exception(exc)
            raise
        finally:
            with self.lock:
                del self.pending[key]

    def _resolve(self, key, adapter, path, settings):
        with connect(self.database) as db:
            row = db.execute("""
                SELECT object_key, url, expires_at, updated_at FROM upload_cache
                WHERE provider=? AND account_id=? AND file_hash=?
            """, key).fetchone()
        now = int(time.time())
        ttl = settings.tos_expires if key[0] == "tos" else settings.unknown_url_ttl
        if row:
            cutoff = row["updated_at"] + ttl
            if key[0] != "tos":
                cutoff = expires_at(row["url"], cutoff)
            expiry = min(row["expires_at"], cutoff)
            if expiry > now + settings.url_margin:
                return UploadResult(row["url"], row["object_key"], expiry)
        result = adapter.upload(path, settings, row["object_key"] if row else None)
        now = int(time.time())
        expiry = expires_at(result.url, now + ttl)
        if result.expires_at is not None:
            expiry = min(result.expires_at, expiry)
        if expiry <= now + settings.url_margin:
            raise ValueError("上传链接有效期不足，请检查签名时长和余量")
        with self.lock:
            if self.settings is settings:
                with connect(self.database) as db, db:
                    db.execute("""
                        INSERT INTO upload_cache VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(provider, account_id, file_hash) DO UPDATE SET
                            object_key=excluded.object_key, url=excluded.url,
                            expires_at=excluded.expires_at, updated_at=excluded.updated_at
                    """, (*key, result.object_key, result.url, expiry, now, now))
        return UploadResult(result.url, result.object_key, expiry)
