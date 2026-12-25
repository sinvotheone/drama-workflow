from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from backend.api.dependencies import DatabaseConnection
from backend.db import settings as settings_db
from backend.schemas.settings import PromptInput, PromptTemplate

router = APIRouter(prefix="/api/settings")



def validate_prompt(prompt: PromptInput) -> PromptInput:
    name = prompt.name.strip()
    if not name or not prompt.content.strip():
        raise HTTPException(422, "名称和提示词正文不能为空")
    return prompt.model_copy(update={"name": name})


ValidatedPrompt = Annotated[PromptInput, Depends(validate_prompt)]

@router.get("/prompts", response_model=list[PromptTemplate])
def list_prompts(db: DatabaseConnection):
    return settings_db.list_prompts(db)


@router.post("/prompts", response_model=PromptTemplate, status_code=201)
def create_prompt(prompt: ValidatedPrompt, db: DatabaseConnection):
    return settings_db.create_prompt(db, name=prompt.name, stage=prompt.stage, content=prompt.content)


@router.put("/prompts/{prompt_id}", response_model=PromptTemplate)
def save_prompt(prompt_id: int, prompt: ValidatedPrompt, db: DatabaseConnection):
    saved = settings_db.update_prompt(
        db, prompt_id, name=prompt.name, stage=prompt.stage, content=prompt.content,
    )
    if saved is None:
        raise HTTPException(404, "提示词不存在")
    return saved


@router.delete("/prompts/{prompt_id}", status_code=204)
def delete_prompt(prompt_id: int, db: DatabaseConnection):
    settings_db.delete_prompt(db, prompt_id)
    return Response(status_code=204)
