"""Original resumes uploaded by the user, stored byte-for-byte (encrypted at rest)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.crypto import EncryptedJSON, EncryptedString
from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.models.enums import ParseStatus, str_enum


class Resume(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "resumes"
    __table_args__ = (UniqueConstraint("user_id", "sha256", name="uq_resumes_user_sha256"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    label: Mapped[str | None] = mapped_column(String(100))
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    # SHA-256 of the original bytes: proves the file sent out is exactly what was uploaded.
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    # The primary resume is the one used as-is in SAME_RESUME mode.
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Parsing results (Phase 2). The original file is never touched by parsing.
    parse_status: Mapped[ParseStatus] = mapped_column(
        str_enum(ParseStatus, "parse_status"), default=ParseStatus.NOT_PARSED,
        server_default=ParseStatus.NOT_PARSED.value, nullable=False,
    )
    parse_method: Mapped[str | None] = mapped_column(String(20))  # "rules" or "rules+llm"
    parsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    parse_error: Mapped[str | None] = mapped_column(String(500))
    extracted_text: Mapped[str | None] = mapped_column(EncryptedString())
    extracted_data: Mapped[dict[str, Any] | None] = mapped_column(EncryptedJSON())
