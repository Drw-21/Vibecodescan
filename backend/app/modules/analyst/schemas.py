import uuid
from datetime import datetime
from typing import Any

from pydantic import Field

from app.core.schemas import Input, Output


class QuestionCreate(Input):
    question: str = Field(min_length=3, max_length=1000)
    # Leave out to start a new conversation.
    conversation_id: uuid.UUID | None = None


class QuestionOutput(Output):
    id: uuid.UUID
    conversation_id: uuid.UUID
    question: str
    status: str
    answer: str | None
    problem: str | None
    evidence: list[dict[str, Any]]
    created_at: datetime
    finished_at: datetime | None


class AnalystStatus(Output):
    # "ready", "not_configured", "switched_off" or "limit_reached".
    status: str
    questions_left: int
