from typing import Literal

from pydantic import BaseModel, Field

PromptStage = Literal["rewrite", "assets", "storyboard"]


class PromptInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    stage: PromptStage
    content: str = Field(min_length=1)


class PromptTemplate(PromptInput):
    id: int
