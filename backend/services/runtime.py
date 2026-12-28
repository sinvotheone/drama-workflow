import sqlite3
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, SecretStr

Limit = Annotated[int, Field(ge=1, le=128, strict=True)]
Seconds = Annotated[int, Field(ge=1, le=86400, strict=True)]


class RuntimeSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_concurrency: Limit = 3
    video_concurrency: Limit = 3
    upload_concurrency: Limit = 8
    poll_concurrency: Limit = 10
    download_concurrency: Limit = 4
    request_timeout: Seconds = 600
    poll_interval: Seconds = 20
    poll_timeout: Seconds = 3600
    unknown_url_ttl: Seconds = 1800
    url_margin: int = Field(default=600, ge=0, le=86400, strict=True)
    tos_region: str = Field(default="cn-beijing", pattern=r"^[a-z0-9-]+$")
    tos_endpoint: str = Field(default="tos-cn-beijing.volces.com", pattern=r"^(https://)?[a-zA-Z0-9.-]+/?$")
    tos_bucket: str = Field(default="", pattern=r"^[a-z0-9-]*$")
    tos_expires: int = Field(default=3600, ge=60, le=604800, strict=True)
    access_key: SecretStr = Field(default=SecretStr(""), exclude=True)
    secret_key: SecretStr = Field(default=SecretStr(""), exclude=True)

    def public(self):
        return self.model_dump() | {"has_tos_keys": bool(self.access_key and self.secret_key)}


def read_settings(db: sqlite3.Connection) -> RuntimeSettings:
    """读运行配置 并发 tos等"""
    row = db.execute("SELECT config, access_key, secret_key FROM runtime_settings WHERE id=1").fetchone()
    if not row:
        return RuntimeSettings()
    return RuntimeSettings.model_validate_json(row[0]).model_copy(update={
        "access_key": SecretStr(row[1]), "secret_key": SecretStr(row[2]),
    })
