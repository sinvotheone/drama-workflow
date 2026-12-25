from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from backend.schemas.settings import PromptStage
from backend.schemas.workflow import WorkspacePosition

MAX_NOVEL_BYTES = 16 * 1024 * 1024
SourceEncoding = Literal["utf-8", "utf-8-sig", "utf-16", "gb18030"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class ChapterRange(BaseModel):
    title: Title
    start_line: int = Field(ge=0)
    end_line: int = Field(ge=1)


class NovelPreview(BaseModel):
    source: str
    encoding: SourceEncoding
    method: Literal["heading", "number", "plain"]
    chapters: list[ChapterRange]


class ProjectInput(BaseModel):
    title: Title
    source_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    encoding: SourceEncoding
    source: str = Field(min_length=1, max_length=MAX_NOVEL_BYTES)
    chapters: list[ChapterRange] = Field(min_length=1)


class ChapterLayout(BaseModel):
    current_chapter: int = Field(default=0, ge=0)
    layout_version: int = Field(ge=1)
    chapters: list[ChapterRange] = Field(min_length=1)


class ChapterInfo(ChapterRange):
    has_script: bool
    asset_count: int
    shot_count: int
    revision: int


class ProjectSummary(WorkspacePosition):
    id: int
    title: str
    source_name: str
    encoding: SourceEncoding
    char_count: int
    chapter_count: int
    created_at: str


class ProjectDetail(ProjectSummary):
    source: str
    chapters: list[ChapterInfo]
    prompt_ids: dict[PromptStage, int]
