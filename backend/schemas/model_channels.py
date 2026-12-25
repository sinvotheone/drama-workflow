from typing import Annotated, Literal

from pydantic import AfterValidator, AnyHttpUrl, BaseModel, Field, SecretStr, StringConstraints, field_validator, model_validator

from backend.protocols.registry import resolve_protocol

ModelKind = Literal["image", "video"]
ModelId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


def validate_base_url(url: AnyHttpUrl) -> AnyHttpUrl:
    if url.username is not None or url.password is not None or url.fragment is not None:
        raise ValueError("Base URL 不支持内嵌账号、密码或 URL 片段")
    return url


BaseURL = Annotated[AnyHttpUrl, AfterValidator(validate_base_url)]


class ChannelInput(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    kind: ModelKind
    protocol_id: str | None = None
    base_url: BaseURL
    models: list[ModelId] = Field(default_factory=list)
    api_key: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def validate_protocol(self):
        self.protocol_id = resolve_protocol(self.kind, self.protocol_id)
        return self

    @field_validator("models")
    @classmethod
    def deduplicate_models(cls, models: list[str]) -> list[str]:
        return list(dict.fromkeys(models))


class Channel(BaseModel):
    id: int
    name: str
    kind: ModelKind
    protocol_id: str | None
    base_url: str
    models: list[str]
    has_api_key: bool


class ChannelKey(BaseModel):
    api_key: str


class ProbeInput(BaseModel):
    channel_id: int | None = None
    base_url: BaseURL | None = None
    api_key: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def require_target(self):
        if self.base_url is None and self.channel_id is None:
            raise ValueError("请填写 Base URL 或选择已保存的渠道")
        return self


class ProbeResult(BaseModel):
    reachable: bool
    ok: bool = False
    suggested_base_url: str | None = None
    status_code: int | None = None
    error: str | None = None
