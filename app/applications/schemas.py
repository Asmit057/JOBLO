import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.database.models.applications import ApplicationMode, ApplicationStatus, ConfirmationType
from app.database.models.enums import ApplyChannel


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    status: ApplicationStatus
    mode: ApplicationMode
    channel: ApplyChannel
    source_key: str
    company_name: str
    job_title: str
    original_url: str
    match_score: int | None
    confirmation_type: ConfirmationType | None = Field(
        description="PAGE / EMAIL_SENT = confirmed by the system; MANUAL = reported by you")
    submitted_at: datetime | None
    dry_run_at: datetime | None
    attempts: int
    error: str | None
    created_at: datetime
    updated_at: datetime


class ApplicationLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime
    level: str
    event: str
    message: str


class ApplicationDetail(ApplicationOut):
    apply_url: str | None
    resume_id: uuid.UUID | None
    resume_sha256: str | None
    resume_note: str | None
    generated_resume_id: uuid.UUID | None = Field(default=None, description="Tailored resume used, if any")
    decision: dict[str, Any]
    answers: list[dict[str, Any]] | None = Field(
        description="Exactly what was filled in, and where each value came from")
    pending_questions: list[dict[str, Any]]
    confirmation_text: str | None
    has_evidence: bool
    status_changed_at: datetime | None = None
    interview_at: datetime | None = None
    notes: str | None = None
    suggested_status: str | None = Field(default=None, description="Suggested from a company reply; accept or dismiss")
    suggestion_reason: str | None = None
    logs: list[ApplicationLogOut]


class ApplicationPage(BaseModel):
    total: int
    items: list[ApplicationOut]


class RunResult(BaseModel):
    dry_run: bool
    queued: dict[str, int]
    results: dict[str, int]
    processed: list[dict[str, Any]]
    notifications: dict[str, Any] | None = Field(default=None, description="Result of emailing new notifications")


class AnswerSubmission(BaseModel):
    answers: dict[str, str] = Field(description="Pending question key -> your answer (saved to your Answer Bank)")


class ApplyRequest(BaseModel):
    run_now: bool = Field(default=False, description="Start the application immediately (respects dry-run mode)")


class AssistKit(BaseModel):
    application_id: uuid.UUID
    original_url: str
    apply_url: str | None
    resume_download: str | None
    profile: dict[str, str] = Field(description="Your verified details, ready to copy")
    answers: list[dict[str, str]] = Field(description="Your verified Answer Bank entries")
    prepared: list[dict[str, Any]] | None = Field(description="Values prepared by automation (e.g. the email draft)")
    next_step: str
