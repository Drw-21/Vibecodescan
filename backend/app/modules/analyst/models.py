import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TenantMixin, tenant_table


class AnalystQuestion(TenantMixin, Base):
    """A question, its answer, and every figure the answer was allowed to use."""

    __tablename__ = "analyst_questions"
    __table_args__ = tenant_table(
        CheckConstraint("status IN ('working', 'answered', 'failed')", name="status"),
        Index(None, "organization_id", "user_id", "id"),
        Index(None, "organization_id", "created_at"),
    )

    # Only the person who asked can read it.
    user_id: Mapped[uuid.UUID]
    # The first question of the conversation.
    conversation_id: Mapped[uuid.UUID]
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="working")
    answer: Mapped[str | None] = mapped_column(Text)
    # Why there is no answer.
    problem: Mapped[str | None] = mapped_column(String(300))
    # Each lookup: {"tool", "input", "result"}.
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    model: Mapped[str | None] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    finished_at: Mapped[datetime | None]
