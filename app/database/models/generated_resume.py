import uuid
from typing import Any

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.crypto import EncryptedJSON
from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin


class GeneratedResume(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A job-specific resume built only from verified profile facts (re-ordered/selected, never invented)."""

    __tablename__ = "generated_resumes"
    __table_args__ = (UniqueConstraint("user_id", "job_id", "version", name="uq_generated_resumes_user_job_version"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True, nullable=False)
    application_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), default="application/pdf", nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    profile_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON(), nullable=False)   # structured resume (PII)
    changes: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)  # what was emphasised
