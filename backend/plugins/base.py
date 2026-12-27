from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StringConstraints, model_validator

from backend.protocols.base import Connection
from backend.uploaders import UploadManager

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Mode = Literal["text", "reference", "first_frame", "first_last_frame"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Capabilities(Contract):
    upload_notice: str = ""
    note: str = ""
    modes: tuple[Mode, ...] = Field(min_length=1)
    durations: tuple[PositiveInt, ...] = Field(min_length=1)
    resolutions: tuple[Text, ...] = Field(min_length=1)
    aspect_ratios: tuple[Text, ...] = Field(min_length=1)
    max_images: int = Field(default=0, ge=0)
    max_videos: int = Field(default=0, ge=0)
    max_audios: int = Field(default=0, ge=0)
    max_total_references: PositiveInt | None = None
    max_audio_seconds: PositiveInt | None = None
    audio_requires_image: bool = False
    prompt_max_chars: PositiveInt | None = None


class VideoModel(Contract):
    id: Text = Field(max_length=240)
    name: Text
    capabilities: Capabilities


class Reference(Contract):
    kind: Literal["image", "video", "audio"]
    path: Path
    role: Literal["reference", "first_frame", "last_frame"] = "reference"
    seconds: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class VideoRequest(Contract):
    model: Text
    prompt: Text
    duration: PositiveInt
    resolution: Text
    aspect_ratio: Text
    mode: Mode
    references: tuple[Reference, ...] = ()

    def validate_for(self, model: VideoModel) -> None:
        caps = model.capabilities
        if self.model != model.id or self.mode not in caps.modes:
            raise ValueError("模型或生成模式不匹配")
        if (self.duration not in caps.durations or self.resolution not in caps.resolutions
                or self.aspect_ratio not in caps.aspect_ratios):
            raise ValueError("模型不支持所选时长、分辨率或比例")
        if caps.prompt_max_chars and len(self.prompt) > caps.prompt_max_chars:
            raise ValueError("提示词超长")
        refs = self.references
        if self.mode == "text" and refs:
            raise ValueError("文生视频不能包含参考素材")
        if self.mode == "reference" and (not refs or any(r.role != "reference" for r in refs)):
            raise ValueError("参考模式需要普通参考素材")
        if self.mode in ("first_frame", "first_last_frame"):
            roles = ["first_frame"] if self.mode == "first_frame" else ["first_frame", "last_frame"]
            if [r.role for r in refs] != roles or any(r.kind != "image" for r in refs):
                raise ValueError("请按顺序提供首尾帧图片")
        if caps.max_total_references and len(refs) > caps.max_total_references:
            raise ValueError("参考素材总数超限")
        for kind, limit in (("image", caps.max_images), ("video", caps.max_videos), ("audio", caps.max_audios)):
            if sum(r.kind == kind for r in refs) > limit:
                raise ValueError(f"{kind} 素材数量超限")
        audio = [r for r in refs if r.kind == "audio"]
        if audio and caps.audio_requires_image and not any(r.kind == "image" for r in refs):
            raise ValueError("音频必须搭配图片")
        if caps.max_audio_seconds and (any(r.seconds is None for r in audio)
                                       or sum(r.seconds or 0 for r in audio) > caps.max_audio_seconds):
            raise ValueError("音频时长未知或超过限制")


class TaskResult(Contract):
    task_id: Text
    status: Literal["queued", "running", "completed", "failed"]
    progress: float | None = Field(default=None, ge=0, le=100)
    result_url: Text | None = None
    error: Text | None = None

    @model_validator(mode="after")
    def check_error(self):
        if self.status == "failed" and not self.error:
            raise ValueError("任务失败时需要提供原因")
        return self


@dataclass(frozen=True)
class PluginContext:
    connection: Connection
    directory: Path
    settings: Mapping[str, object] = field(default_factory=dict, repr=False)
    uploaders: UploadManager | None = field(default=None, repr=False)
    request_timeout: int = 600


class VideoPlugin(ABC):
    def __init__(self, context: PluginContext):
        self.context = context

    def validate_request(self, request: VideoRequest, model: VideoModel) -> None:
        """Optional preflight. Raise ValueError with a user-safe message before any upload."""

    @abstractmethod
    def get_models(self) -> list[VideoModel]:
        """Read local or remote models and normalize their capabilities."""

    @abstractmethod
    def prepare_references(self, request: VideoRequest) -> dict:
        """Prepare provider-specific media fields in reference order."""

    @abstractmethod
    def submit(self, request: VideoRequest, media: dict) -> str:
        """Submit once and return the provider task ID."""

    @abstractmethod
    def query(self, task_id: str) -> TaskResult:
        """Query once. The host controls polling intervals."""

    @abstractmethod
    def download(self, result: TaskResult, output_path: Path) -> None:
        """Download the completed task to the host-selected file."""
