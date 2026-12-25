from fastapi import APIRouter, HTTPException

from backend.api.dependencies import DatabaseConnection
from backend.db import workflow
from backend.schemas.settings import PromptStage
from backend.schemas.workflow import ChapterDraft, PromptSelection, WorkspacePosition

router = APIRouter(prefix="/api/projects/{project_id}/workflow")


@router.put("/position", status_code=204)
def update_position(project_id: int, cursor: WorkspacePosition, db: DatabaseConnection):
    if not workflow.move_to(db, project_id, cursor.current_step, cursor.current_chapter, cursor.layout_version):
        raise HTTPException(409, "项目或章节已变更，请重新打开项目")


@router.put("/prompts/{stage}", status_code=204)
def select_prompt(project_id: int, stage: PromptStage, selection: PromptSelection, db: DatabaseConnection):
    if not workflow.select_prompt(db, project_id, stage, selection.prompt_id):
        raise HTTPException(404, "项目或对应阶段的提示词已不存在，请重新打开项目")


@router.get("/chapters/{position}", response_model=ChapterDraft)
def read_draft(project_id: int, position: int, db: DatabaseConnection):
    draft = workflow.get_draft(db, project_id, position)
    if draft is None:
        raise HTTPException(404, "未找到此章节")
    return draft


@router.put("/chapters/{position}", response_model=ChapterDraft)
def save_draft(project_id: int, position: int, draft: ChapterDraft, db: DatabaseConnection):
    if not workflow.save_draft(db, project_id, position, **draft.model_dump()):
        raise HTTPException(409, "分章或草稿已有更新，请先复制未保存的文字，再重新打开项目")
    return draft.model_copy(update={"revision": draft.revision + 1})
