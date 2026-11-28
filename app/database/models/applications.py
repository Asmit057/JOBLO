"""Job applications and their step-by-step logs.

An application is only APPLIED with real evidence: a detected confirmation page (ATS form), an email accepted by
your mail server (email apply), or your own confirmation (user-assisted). Anything else stays NEEDS_REVIEW/FAILED.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.crypto import EncryptedJSON, EncryptedString
from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, utcnow
from app.database.models.enums import ApplyChannel, str_enum


class ApplicationStatus(StrEnum):
    PENDING_APPROVAL = "PENDING_APPROVAL"      # waiting for your OK
    NEEDS_INPUT = "NEEDS_INPUT"                # a required question has no verified answer: answer it
    READY_TO_APPLY = "READY_TO_APPLY"          # queued for submission
    SUBMITTING = "SUBMITTING"
    APPLIED = "APPLIED"                        # submission confirmed (see confirmation_type)
    NEEDS_REVIEW = "NEEDS_REVIEW"              # submitted, but no confirmation detected: check manually
    APPLICATION_FAILED = "APPLICATION_FAILED"
    ASSISTED = "ASSISTED"                      # you apply via the original link (kit provided)
    CANCELLED = "CANCELLED"
    SHORTLISTED = "SHORTLISTED"
    INTERVIEW_SCHEDULED = "INTERVIEW_SCHEDULED"
    REJECTED = "REJECTED"
    OFFER_RECEIVED = "OFFER_RECEIVED"


class ApplicationMode(StrEnum):
    AUTO = "AUTO"            # submitted automatically under your rules
    APPROVED = "APPROVED"    # you approved it
    ASSISTED = "ASSISTED"    # you submitted it yourself


class ConfirmationType(StrEnum):
    PAGE = "PAGE"            # the ATS showed a confirmation after submit
    EMAIL_SENT = "EMAIL_SENT"  # your mail server accepted the application email
    MANUAL = "MANUAL"        # you reported that you submitted it


class Application(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_applications_user_job"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True, nullable=False)
    job_match_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job_matches.id", ondelete="SET NULL"))
    status: Mapped[ApplicationStatus] = mapped_column(str_enum(ApplicationStatus, "application_status"),
                                                      index=True, nullable=False)
    mode: Mapped[ApplicationMode] = mapped_column(str_enum(ApplicationMode, "application_mode"), nullable=False)
    channel: Mapped[ApplyChannel] = mapped_column(str_enum(ApplyChannel, "apply_channel"), nullable=False)
    source_key: Mapped[str] = mapped_column(String(50), nullable=False)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    job_title: Mapped[str] = mapped_column(String(300), nullable=False)
    original_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    apply_url: Mapped[str | None] = mapped_column(String(2000))
    match_score: Mapped[int | None] = mapped_column(Integer)

    resume_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("resumes.id", ondelete="SET NULL"))
    resume_sha256: Mapped[str | None] = mapped_column(String(64))
    resume_note: Mapped[str | None] = mapped_column(String(500))
    generated_resume_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("generated_resumes.id", ondelete="SET NULL"))

    decision: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    answers: Mapped[list[dict[str, Any]] | None] = mapped_column(EncryptedJSON())       # what was filled in (PII)
    pending_questions: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)

    confirmation_type: Mapped[ConfirmationType | None] = mapped_column(str_enum(ConfirmationType,
                                                                                "confirmation_type"))
    confirmation_text: Mapped[str | None] = mapped_column(String(1000))
    evidence_key: Mapped[str | None] = mapped_column(String(500))  # encrypted screenshot in storage
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dry_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(String(2000))

    # Tracking after submission (Phase 8)
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(EncryptedString())
    # A status suggested from a company reply in your inbox; applied only when you accept it.
    suggested_status: Mapped[str | None] = mapped_column(String(30))
    suggestion_reason: Mapped[str | None] = mapped_column(String(1000))
    suggestion_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApplicationLog(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "application_logs"

    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True,
                                                      nullable=False)
    level: Mapped[str] = mapped_column(String(10), default="INFO", nullable=False)
    event: Mapped[str] = mapped_column(String(50), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now(),
                                                 index=True, nullable=False)
