"""Candidate profile and its verifiable facts (skills, education, experience, ...)."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.crypto import EncryptedString
from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.models.enums import DataSource, Proficiency, str_enum


class CandidateProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "candidate_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(EncryptedString())  # PII, encrypted at rest
    current_location: Mapped[str | None] = mapped_column(String(200))
    total_experience_years: Mapped[float | None] = mapped_column(Float)
    current_designation: Mapped[str | None] = mapped_column(String(200))
    current_company: Mapped[str | None] = mapped_column(String(200))
    current_salary: Mapped[int | None] = mapped_column(BigInteger)
    expected_salary_min: Mapped[int | None] = mapped_column(BigInteger)
    expected_salary_max: Mapped[int | None] = mapped_column(BigInteger)
    salary_currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR", nullable=False)
    notice_period_days: Mapped[int | None] = mapped_column(Integer)
    summary: Mapped[str | None] = mapped_column(Text)
    linkedin_url: Mapped[str | None] = mapped_column(String(500))
    github_url: Mapped[str | None] = mapped_column(String(500))
    portfolio_url: Mapped[str | None] = mapped_column(String(500))

    # Automation may only use a profile the user has explicitly verified.
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Profile fields filled from a resume that the user has not reviewed yet.
    unverified_fields: Mapped[list[str]] = mapped_column(
        JSONType, default=list, server_default=text("'[]'"), nullable=False
    )
    embedding: Mapped[list[float] | None] = mapped_column(JSONType)
    embedding_model: Mapped[str | None] = mapped_column(String(100))
    embedding_hash: Mapped[str | None] = mapped_column(String(64))

    skills: Mapped[list["CandidateSkill"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="CandidateSkill.created_at"
    )
    education: Mapped[list["Education"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="Education.created_at"
    )
    experience: Mapped[list["Experience"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="Experience.created_at"
    )
    certifications: Mapped[list["Certification"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="Certification.created_at"
    )
    projects: Mapped[list["Project"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="Project.created_at"
    )


class _ProfileItemMixin(UUIDPrimaryKeyMixin, TimestampMixin):
    profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    source: Mapped[DataSource] = mapped_column(
        str_enum(DataSource, "data_source"), default=DataSource.MANUAL, nullable=False
    )
    is_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Which uploaded resume this fact was extracted from (None for manual entries).
    source_resume_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resumes.id", ondelete="SET NULL"), index=True
    )


class CandidateSkill(_ProfileItemMixin, Base):
    __tablename__ = "candidate_skills"
    __table_args__ = (UniqueConstraint("profile_id", "normalized_name", name="uq_candidate_skills_profile_name"),)

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    years_experience: Mapped[float | None] = mapped_column(Float)
    proficiency: Mapped[Proficiency | None] = mapped_column(str_enum(Proficiency, "proficiency"))


class Education(_ProfileItemMixin, Base):
    __tablename__ = "education"

    institution: Mapped[str] = mapped_column(String(255), nullable=False)
    degree: Mapped[str] = mapped_column(String(200), nullable=False)
    field_of_study: Mapped[str | None] = mapped_column(String(200))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    grade: Mapped[str | None] = mapped_column(String(50))


class Experience(_ProfileItemMixin, Base):
    __tablename__ = "experience"

    company: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str | None] = mapped_column(String(200))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    achievements: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    technologies: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)


class Certification(_ProfileItemMixin, Base):
    __tablename__ = "certifications"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    issuer: Mapped[str | None] = mapped_column(String(255))
    issue_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    credential_id: Mapped[str | None] = mapped_column(String(255))
    credential_url: Mapped[str | None] = mapped_column(String(500))


class Project(_ProfileItemMixin, Base):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    technologies: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    url: Mapped[str | None] = mapped_column(String(500))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
