from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator


class Step(StrEnum):
    NOVEL_SPLIT = "novel_split"
    SCRIPT_REWRITE = "script_rewrite"
    ASSETS = "assets"
    STORYBOARD = "storyboard"
    VIDEO = "video"


class WorkspacePosition(BaseModel):
    current_step: Step
    current_chapter: int = Field(ge=0)
    layout_version: int = Field(ge=1)


class PromptSelection(BaseModel):
    prompt_id: int | None = Field(gt=0)


AssetId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class Asset(BaseModel):
    id: AssetId
    kind: Literal["character", "scene", "prop"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    prompt: str = ""


class Shot(BaseModel):
    prompt: Annotated[str, StringConstraints(min_length=1, strip_whitespace=True)]
    duration: int | None = Field(default=None, gt=0)
    asset_ids: list[AssetId] = Field(default_factory=list)


class ChapterDraft(BaseModel):
    layout_version: int = Field(ge=1)
    revision: int = Field(ge=0)
    script: str = ""
    assets: list[Asset] = Field(default_factory=list)
    shots: list[Shot] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_links(self):
        ids = {asset.id for asset in self.assets}
        if len(ids) != len(self.assets):
            raise ValueError("本章有重复的资产 ID")
        for shot in self.shots:
            if len(set(shot.asset_ids)) != len(shot.asset_ids) or not ids.issuperset(shot.asset_ids):
                raise ValueError("分镜引用的资产重复或不属于本章")
        return self
