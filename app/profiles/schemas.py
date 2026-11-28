import uuid
from datetime import date, datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator, model_validator

from app.database.models.enums import DataSource, Proficiency


def _clean_str_list(values: list[str] | None, *, max_items: int = 50, max_len: int = 100) -> list[str] | None:
    if values is None:
        return None
    seen: dict[str, str] = {}
    for raw in values:
        item = raw.strip()
        if not item:
            continue
        if len(item) > max_len:
            raise ValueError(f"Items must be at most {max_len} characters")
        seen.setdefault(item.lower(), item)
    if len(seen) > max_items:
        raise ValueError(f"At most {max_items} items allowed")
    return list(seen.values())


class _DateRangeMixin:
    @model_validator(mode="after")
    def _check_dates(self) -> Self:
        start = getattr(self, "start_date", None) or getattr(self, "issue_date", None)
        end = getattr(self, "end_date", None) or getattr(self, "expiry_date", None)
        if start and end and end < start:
            raise ValueError("End date cannot be before start date")
        return self


class _ItemOutBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source: DataSource
    is_verified: bool
    created_at: datetime
    updated_at: datetime


class _ItemUpdateBase(BaseModel):
    # Any edit by the user counts as a review; set False explicitly to flag something for later.
    is_verified: bool | None = None


# ---------- Skills ----------
class SkillCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    years_experience: float | None = Field(default=None, ge=0, le=60)
    proficiency: Proficiency | None = None

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class SkillUpdate(_ItemUpdateBase):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    years_experience: float | None = Field(default=None, ge=0, le=60)
    proficiency: Proficiency | None = None


class SkillOut(_ItemOutBase):
    name: str
    years_experience: float | None
    proficiency: Proficiency | None


# ---------- Education ----------
class EducationCreate(_DateRangeMixin, BaseModel):
    institution: str = Field(min_length=1, max_length=255)
    degree: str = Field(min_length=1, max_length=200)
    field_of_study: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    grade: str | None = Field(default=None, max_length=50)


class EducationUpdate(_DateRangeMixin, _ItemUpdateBase):
    institution: str | None = Field(default=None, min_length=1, max_length=255)
    degree: str | None = Field(default=None, min_length=1, max_length=200)
    field_of_study: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    grade: str | None = Field(default=None, max_length=50)


class EducationOut(_ItemOutBase):
    institution: str
    degree: str
    field_of_study: str | None
    start_date: date | None
    end_date: date | None
    grade: str | None


# ---------- Experience ----------
class ExperienceCreate(_DateRangeMixin, BaseModel):
    company: str = Field(min_length=1, max_length=255)
    title: str = Field(min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool = False
    description: str | None = Field(default=None, max_length=10_000)
    achievements: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)

    @field_validator("achievements")
    @classmethod
    def _ach(cls, v: list[str]) -> list[str]:
        return _clean_str_list(v, max_items=30, max_len=1000) or []

    @field_validator("technologies")
    @classmethod
    def _tech(cls, v: list[str]) -> list[str]:
        return _clean_str_list(v) or []


class ExperienceUpdate(_DateRangeMixin, _ItemUpdateBase):
    company: str | None = Field(default=None, min_length=1, max_length=255)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool | None = None
    description: str | None = Field(default=None, max_length=10_000)
    achievements: list[str] | None = None
    technologies: list[str] | None = None

    @field_validator("achievements")
    @classmethod
    def _ach(cls, v: list[str] | None) -> list[str] | None:
        return _clean_str_list(v, max_items=30, max_len=1000)

    @field_validator("technologies")
    @classmethod
    def _tech(cls, v: list[str] | None) -> list[str] | None:
        return _clean_str_list(v)


class ExperienceOut(_ItemOutBase):
    company: str
    title: str
    location: str | None
    start_date: date | None
    end_date: date | None
    is_current: bool
    description: str | None
    achievements: list[str]
    technologies: list[str]


# ---------- Certifications ----------
class CertificationCreate(_DateRangeMixin, BaseModel):
    name: str = Field(min_length=1, max_length=255)
    issuer: str | None = Field(default=None, max_length=255)
    issue_date: date | None = None
    expiry_date: date | None = None
    credential_id: str | None = Field(default=None, max_length=255)
    credential_url: HttpUrl | None = None


class CertificationUpdate(_DateRangeMixin, _ItemUpdateBase):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    issuer: str | None = Field(default=None, max_length=255)
    issue_date: date | None = None
    expiry_date: date | None = None
    credential_id: str | None = Field(default=None, max_length=255)
    credential_url: HttpUrl | None = None


class CertificationOut(_ItemOutBase):
    name: str
    issuer: str | None
    issue_date: date | None
    expiry_date: date | None
    credential_id: str | None
    credential_url: str | None


# ---------- Projects ----------
class ProjectCreate(_DateRangeMixin, BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=10_000)
    technologies: list[str] = Field(default_factory=list)
    url: HttpUrl | None = None
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("technologies")
    @classmethod
    def _tech(cls, v: list[str]) -> list[str]:
        return _clean_str_list(v) or []


class ProjectUpdate(_DateRangeMixin, _ItemUpdateBase):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=10_000)
    technologies: list[str] | None = None
    url: HttpUrl | None = None
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("technologies")
    @classmethod
    def _tech(cls, v: list[str] | None) -> list[str] | None:
        return _clean_str_list(v)


class ProjectOut(_ItemOutBase):
    name: str
    description: str | None
    technologies: list[str]
    url: str | None
    start_date: date | None
    end_date: date | None


# ---------- Profile ----------
class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32, pattern=r"^\+?[0-9 ()\-]{6,32}$")
    current_location: str | None = Field(default=None, max_length=200)
    total_experience_years: float | None = Field(default=None, ge=0, le=60)
    current_designation: str | None = Field(default=None, max_length=200)
    current_company: str | None = Field(default=None, max_length=200)
    current_salary: int | None = Field(default=None, ge=0)
    expected_salary_min: int | None = Field(default=None, ge=0)
    expected_salary_max: int | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    notice_period_days: int | None = Field(default=None, ge=0, le=365)
    summary: str | None = Field(default=None, max_length=5000)
    linkedin_url: HttpUrl | None = None
    github_url: HttpUrl | None = None
    portfolio_url: HttpUrl | None = None

    @model_validator(mode="after")
    def _salary_range(self) -> Self:
        lo, hi = self.expected_salary_min, self.expected_salary_max
        if lo is not None and hi is not None and hi < lo:
            raise ValueError("expected_salary_max cannot be less than expected_salary_min")
        return self


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    contact_email: str | None
    phone: str | None
    current_location: str | None
    total_experience_years: float | None
    current_designation: str | None
    current_company: str | None
    current_salary: int | None
    expected_salary_min: int | None
    expected_salary_max: int | None
    salary_currency: str
    notice_period_days: int | None
    summary: str | None
    linkedin_url: str | None
    github_url: str | None
    portfolio_url: str | None
    is_verified: bool
    verified_at: datetime | None
    unverified_fields: list[str] = Field(description="Fields filled from a resume that still need your review")
    created_at: datetime
    updated_at: datetime
    skills: list[SkillOut]
    education: list[EducationOut]
    experience: list[ExperienceOut]
    certifications: list[CertificationOut]
    projects: list[ProjectOut]


ReviewSection = Literal["skills", "education", "experience", "certifications", "projects"]


class PendingField(BaseModel):
    field: str
    value: Any


class PendingReview(BaseModel):
    profile_fields: list[PendingField]
    skills: list[SkillOut]
    education: list[EducationOut]
    experience: list[ExperienceOut]
    certifications: list[CertificationOut]
    projects: list[ProjectOut]


class ItemDecision(BaseModel):
    section: ReviewSection
    id: uuid.UUID
    action: Literal["verify", "reject"] = Field(description="reject deletes the suggested item")


class ReviewRequest(BaseModel):
    items: list[ItemDecision] = Field(default_factory=list, max_length=500)
    confirm_fields: list[str] = Field(default_factory=list, description="Accept resume-filled fields as-is")
    reject_fields: list[str] = Field(default_factory=list, description="Clear resume-filled fields")


class VerificationStatus(BaseModel):
    is_verified: bool
    verified_at: datetime | None
    unverified_counts: dict[str, int]
    missing_required_fields: list[str]
    can_verify: bool
