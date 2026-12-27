import hashlib
import inspect
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from types import ModuleType
from typing import Literal
from uuid import uuid4

from pydantic import Field, ValidationError

from backend.protocols.base import Connection
from .tianyue import Tianyue
from .base import Contract, PluginContext, Text, VideoPlugin


class Manifest(Contract):
    id: Text = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    name: Text = Field(max_length=100)
    version: Text
    type: Literal["video"]
    api_version: Literal[1]
    entry: Literal["main.py"]
    author: str = ""


TIANYUE = Manifest(id="tianyue", name="Tianyue · 天悦", version="1.0.0", type="video",
                    api_version=1, entry="main.py")


@dataclass
class Entry:
    directory: Path
    manifest: Manifest
    fingerprint: str
    manifest_text: str
    implementation: type[VideoPlugin] | None = None


def read_entry(folder: Path) -> tuple[Entry, bytes]:
    root = folder.resolve()
    if root.parent != folder.parent.resolve():
        raise ValueError("插件目录越界")
    manifest_path, code_path = root / "manifest.json", root / "main.py"
    if any(p.resolve().parent != root for p in (manifest_path, code_path)):
        raise ValueError("插件文件越界")
    raw = manifest_path.read_bytes()
    manifest = Manifest.model_validate_json(raw.decode("utf-8-sig"))
    code = code_path.read_bytes()
    digest = hashlib.sha256(raw + b"\0" + code).hexdigest()
    return Entry(root, manifest, digest, raw.decode("utf-8-sig")), code


def load(entry: Entry, source: bytes) -> type[VideoPlugin]:
    name = "_drama_video_" + uuid4().hex
    module = ModuleType(name)
    module.__file__ = str(entry.directory / entry.manifest.entry)
    sys.modules[name] = module
    try:
        exec(compile(source, module.__file__, "exec", dont_inherit=True), module.__dict__)
        cls = getattr(module, "Plugin", None)
        if not inspect.isclass(cls) or not issubclass(cls, VideoPlugin) or inspect.isabstract(cls):
            raise TypeError("缺少完整的 Plugin 类")
        for method in VideoPlugin.__abstractmethods__ | {'validate_request'}:
            impl = getattr(cls, method)
            if inspect.iscoroutinefunction(impl):
                raise TypeError("需要同步插件方法")
            expected = inspect.signature(getattr(VideoPlugin, method))
            inspect.signature(impl).bind(*expected.parameters)
        inspect.signature(cls).bind(None)
        return cls
    finally:
        sys.modules.pop(name, None)


class VideoRegistry:
    """Per-application registry for explicitly trusted, single-file Python plugins."""

    def __init__(self, directory: Path, uploaders=None):
        self.uploaders = uploaders
        self.root = directory / "video"
        self.root.mkdir(parents=True, exist_ok=True)
        self.config = directory / "enabled-video.json"
        self.lock = RLock()
        self.entries: dict[str, Entry] = {}
        self.errors: list[str] = []
        try:
            data = json.loads(self.config.read_text(encoding="utf8"))
            self.trusted = data if isinstance(data, dict) else {}
        except (ValueError, OSError):
            self.trusted = {}
        self.scan()

    def scan(self):
        with self.lock:
            found, errors, duplicates = {}, [], set()
            for folder in sorted(self.root.iterdir()):
                if not folder.is_dir() or folder.name.startswith("."):
                    continue
                try:
                    entry, source = read_entry(folder)
                except ValidationError:
                    errors.append(f"{folder.name}：清单无效或 API 版本不支持")
                    continue
                except (ValueError, OSError, RuntimeError):
                    errors.append(f"{folder.name}：请检查 manifest.json 和 main.py")
                    continue
                key = entry.manifest.id
                if key == TIANYUE.id:
                    errors.append(f"{folder.name}：与内置插件 ID 冲突")
                    continue
                if key in found:
                    duplicates.add(key)
                found[key] = (entry, source)
            for key in duplicates:
                del found[key]
                errors.append(f"{key}：插件 ID 重复，请保留一个版本")
            for key, (entry, source) in found.items():
                if self.trusted.get(key) != entry.fingerprint:
                    continue
                old = self.entries.get(key)
                if old and old.fingerprint == entry.fingerprint and old.directory == entry.directory:
                    entry.implementation = old.implementation
                if not entry.implementation:
                    try:
                        entry.implementation = load(entry, source)
                    except (Exception, SystemExit) as exc:
                        errors.append(f"{key}：加载失败（{type(exc).__name__}）")
            self.entries = {key: entry for key, (entry, _) in found.items()}
            self.errors = errors
            return self.report()

    def report(self):
        with self.lock:
            return dict(directory=str(self.root), errors=self.errors, plugins=[
                dict(**entry.manifest.model_dump(), fingerprint=entry.fingerprint,
                     enabled=entry.implementation is not None, folder=entry.directory.name)
                for entry in self.entries.values()
            ])

    def enable(self, key: str, fingerprint: str, enabled: bool):
        with self.lock:
            entry = self.entries.get(key)
            if not entry or entry.fingerprint != fingerprint:
                raise ValueError("插件已变化，请重新扫描")
            trusted = self.trusted.copy()
            implementation = None
            if enabled:
                try:
                    current, source = read_entry(entry.directory)
                    if current.fingerprint != fingerprint:
                        raise ValueError
                except (OSError, ValueError, RuntimeError):
                    raise ValueError("插件已变化，请重新扫描") from None
                try:
                    implementation = entry.implementation or load(entry, source)
                except (Exception, SystemExit) as exc:
                    raise ValueError(f"插件加载失败（{type(exc).__name__}），请检查入口及接口实现") from None
                trusted[key] = fingerprint
            else:
                trusted.pop(key, None)
            temp = self.config.with_suffix(".tmp")
            temp.write_text(json.dumps(trusted, indent=2), encoding="utf8")
            temp.replace(self.config)
            self.trusted = trusted
            entry.implementation = implementation
            return self.report()

    def source(self, key: str):
        # Only expose the registered entry point and its manifest, never a client-supplied path.
        if key == TIANYUE.id:
            source = Path(__file__).with_name("tianyue.py").read_text(encoding="utf8")
            return dict(name=TIANYUE.name, version=TIANYUE.version, filename="tianyue.py", source=source,
                        manifest=None, enabled=True)
        with self.lock:
            registered = self.entries.get(key)
            if not registered:
                raise KeyError(key)
            entry, code = read_entry(registered.directory)
            if entry.fingerprint != registered.fingerprint:
                raise ValueError("插件发生变化")
            return dict(name=entry.manifest.name, version=entry.manifest.version, filename="main.py",
                        source=code.decode("utf-8-sig"), manifest=entry.manifest_text,
                        enabled=registered.implementation is not None)

    def enabled(self):
        with self.lock:
            return {TIANYUE.id: TIANYUE} | {key: e.manifest for key, e in self.entries.items() if e.implementation}

    def create(self, key: str, connection: Connection) -> VideoPlugin:
        def context(directory):
            return PluginContext(connection, directory, uploaders=self.uploaders,
                                 request_timeout=self.uploaders.settings.request_timeout if self.uploaders else 600)

        if key == TIANYUE.id:
            return Tianyue(context(Path(__file__).parent))
        with self.lock:
            entry = self.entries.get(key)
            if not entry or not entry.implementation:
                raise ValueError("视频插件未启用")
            cls, directory = entry.implementation, entry.directory
        return cls(context(directory))
