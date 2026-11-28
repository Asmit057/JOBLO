"""Structured resume extraction. Everything here is a *suggestion* until the user verifies it."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
DateStr = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]


class _Lenient(BaseModel):
    # LLM output may carry extra keys; ignore them rather than fail.
    model_config = ConfigDict(extra="ignore")


class ExtractedProfile(_Lenient):
    full_name: Short | None = None
    email: Short | None = None
    phone: Short | None = None
    current_location: Short | None = None
    total_experience_years: float | None = Field(default=None, ge=0, le=60)
    current_designation: Short | None = None
    current_company: Short | None = None
    summary: Long | None = None
    linkedin_url: Short | None = None
    github_url: Short | None = None
    portfolio_url: Short | None = None


class ExtractedSkill(_Lenient):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    years_experience: float | None = Field(default=None, ge=0, le=60)


class ExtractedExperience(_Lenient):
    company: Short
    title: Short
    location: Short | None = None
    start_date: DateStr | None = None
    end_date: DateStr | None = None
    is_current: bool = False
    description: Long | None = None
    achievements: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]] = Field(
        default_factory=list, max_length=30
    )
    technologies: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]] = Field(
        default_factory=list, max_length=50
    )


class ExtractedEducation(_Lenient):
    institution: Short
    degree: Short
    field_of_study: Short | None = None
    start_date: DateStr | None = None
    end_date: DateStr | None = None
    grade: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None


class ExtractedCertification(_Lenient):
    name: Short
    issuer: Short | None = None
    issue_date: DateStr | None = None


class ExtractedProject(_Lenient):
    name: Short
    description: Long | None = None
    technologies: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]] = Field(
        default_factory=list, max_length=50
    )
    url: Short | None = None


class ResumeExtraction(_Lenient):
    profile: ExtractedProfile = Field(default_factory=ExtractedProfile)
    skills: list[ExtractedSkill] = Field(default_factory=list, max_length=200)
    experience: list[ExtractedExperience] = Field(default_factory=list, max_length=50)
    education: list[ExtractedEducation] = Field(default_factory=list, max_length=20)
    certifications: list[ExtractedCertification] = Field(default_factory=list, max_length=50)
    projects: list[ExtractedProject] = Field(default_factory=list, max_length=50)
    method: Literal["rules", "rules+llm"] = "rules"
    warnings: list[str] = Field(default_factory=list)
