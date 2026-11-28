import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.database.models.enums import AnswerCategory, AnswerSource


class AnswerCreate(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    answer: str = Field(min_length=1, max_length=5000)
    category: AnswerCategory = AnswerCategory.OTHER

    @field_validator("question", "answer")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Cannot be blank")
        return v


class AnswerUpdate(BaseModel):
    question: str | None = Field(default=None, min_length=3, max_length=500)
    answer: str | None = Field(default=None, min_length=1, max_length=5000)
    category: AnswerCategory | None = None
    is_verified: bool | None = None


class AnswerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question: str
    answer: str
    category: AnswerCategory
    source: AnswerSource
    is_verified: bool
    usage_count: int
    last_used_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AnswerLookupOut(BaseModel):
    question: str
    match: AnswerOut | None = Field(description="Best verified answer, or null: automation must then ask you")
    score: float = Field(description="Similarity 0-100 between your question and the stored one")
