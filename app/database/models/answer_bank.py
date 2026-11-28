"""Verified answers to application screening questions.

Auto-apply only ever fills a form answer from here or from the verified profile. A required
question with no verified answer pauses the application instead of guessing.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.crypto import EncryptedString
from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.models.enums import AnswerCategory, AnswerSource, str_enum


class AnswerBankEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "answer_bank"
    __table_args__ = (UniqueConstraint("user_id", "normalized_question", name="uq_answer_bank_user_question"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    question: Mapped[str] = mapped_column(String(500), nullable=False)
    normalized_question: Mapped[str] = mapped_column(String(500), nullable=False)
    answer: Mapped[str] = mapped_column(EncryptedString(), nullable=False)  # may hold salary etc.
    category: Mapped[AnswerCategory] = mapped_column(
        str_enum(AnswerCategory, "answer_category"), default=AnswerCategory.OTHER, nullable=False
    )
    source: Mapped[AnswerSource] = mapped_column(
        str_enum(AnswerSource, "answer_source"), default=AnswerSource.MANUAL, nullable=False
    )
    is_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    usage_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
