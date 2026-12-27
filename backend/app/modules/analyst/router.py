import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.modules.analyst import service
from app.modules.analyst.schemas import AnalystStatus, QuestionCreate, QuestionOutput

router = APIRouter(prefix="/organizations/{organization_id}/analyst", tags=["Business analyst"])
ASK = Permission.ANALYST_ASK


@router.get("/status")
def read_status(ctx: Context = allowed(ASK)) -> AnalystStatus:
    return service.status(ctx)


@router.get("/questions")
def read_questions(
    ctx: Context = allowed(ASK), limit: Annotated[int, Query(ge=1, le=100)] = 30
) -> list[QuestionOutput]:
    return service.list_questions(ctx, limit)


@router.post("/questions", status_code=202)
def ask_question(
    data: QuestionCreate, ctx: Context = allowed(ASK), idempotency_key: IdempotencyKey = None
) -> QuestionOutput:
    return service.ask(ctx, idempotency_key, data)


@router.get("/questions/{question_id}")
def read_question(question_id: uuid.UUID, ctx: Context = allowed(ASK)) -> QuestionOutput:
    return service.get_question(ctx, question_id)
