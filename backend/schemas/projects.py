from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

MAX_DOCUMENT_BYTES = 16 * 1024 * 1024
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class ProjectDocument(BaseModel):
    name: str = Field(min_length=1, max_length=255, pattern=r"(?i)^.+\.(md|txt)$")
    content: str = Field(min_length=1, max_length=MAX_DOCUMENT_BYTES)

    @field_validator("content")
    @classmethod
    def validate_document(cls, value: str) -> str:
        if not value.strip() or "\0" in value or len(value.encode("utf-8")) > MAX_DOCUMENT_BYTES:
            raise ValueError("文档内容无效")
        return value


class ProjectInput(BaseModel):
    title: Title
    asset: ProjectDocument
    storyboard: ProjectDocument


class ProjectSummary(BaseModel):
    id: int
    title: str
    created_at: str
    asset_name: str
    storyboard_name: str
    storage_path: str


class ProjectDetail(ProjectSummary):
    asset_content: str
    storyboard_content: str


class AssetPrompt(BaseModel):
    type: Literal["scene", "prop", "character"]
    code: str
    name: str
    variant: str | None
    prompt: str
    prompt_lines: list[int]


class AssetCounts(BaseModel):
    scene: int
    prop: int
    character: int


class AssetPreview(BaseModel):
    counts: AssetCounts
    character_count: int
    assets: list[AssetPrompt]


class StoredAsset(AssetPrompt):
    id: int
    image_path: str | None
    audio_path: str | None
    audio_seconds: float | None
    status: str
    generation_error: str | None


class ProjectLibrary(BaseModel):
    asset_error: str | None = None
    counts: AssetCounts
    character_count: int
    assets: list[StoredAsset]
    title: str
