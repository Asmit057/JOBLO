"""Turn a resume extraction into *unverified* profile entries for the user to review.

Rules:
- Never overwrite a value the user already has; differing values are reported as conflicts.
- Never create duplicates (re-importing the same resume is safe).
- Every created item is source=RESUME, is_verified=False, linked to the resume it came from.
"""

import re
import uuid
from datetime import date
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_engine.schemas import ResumeExtraction
from app.database.models import (
    CandidateProfile,
    CandidateSkill,
    Certification,
    Education,
    Experience,
    Project,
)
from app.database.models.enums import DataSource
from app.profiles.service import invalidate_verification

PROFILE_FIELD_MAP = {
    # extraction field -> profile column
    "full_name": "full_name",
    "email": "contact_email",
    "phone": "phone",
    "current_location": "current_location",
    "total_experience_years": "total_experience_years",
    "current_designation": "current_designation",
    "current_company": "current_company",
    "summary": "summary",
    "linkedin_url": "linkedin_url",
    "github_url": "github_url",
    "portfolio_url": "portfolio_url",
}
URL_FIELDS = {"linkedin_url", "github_url", "portfolio_url"}
PHONE_OK = re.compile(r"^\+?[0-9 ()\-]{6,32}$")
EMAIL_OK = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


class FieldConflict(BaseModel):
    field: str
    current_value: Any
    resume_value: Any


class ImportSummary(BaseModel):
    created: dict[str, int] = Field(default_factory=dict)
    skipped_duplicates: dict[str, int] = Field(default_factory=dict)
    profile_fields_filled: list[str] = Field(default_factory=list)
    conflicts: list[FieldConflict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def parse_partial_date(value: str | None) -> date | None:
    """Accepts 2021-06-15, 2021-06, 2021, Jun 2021, June 2021, 06/2021. Returns the first day of the period."""
    if not value:
        return None
    v = value.strip().lower().replace(",", " ").replace(".", " ")
    if v in {"present", "current", "now", "till date", "ongoing"}:
        return None
    try:
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", v):
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1))
        if m := re.fullmatch(r"(\d{1,2})[/-](\d{4})", v):
            return date(int(m.group(2)), int(m.group(1)), 1)
        if m := re.fullmatch(r"([a-z]{3})[a-z]*\s+(\d{4})", v):
            month = _MONTHS.get(m.group(1))
            return date(int(m.group(2)), month, 1) if month else None
        if m := re.fullmatch(r"(\d{4})", v):
            return date(int(m.group(1)), 1, 1)
    except ValueError:
        return None
    return None


def _clean_url(value: str | None) -> str | None:
    if not value:
        return None
    url = value.strip()
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    return url[:500] if re.fullmatch(r"https?://[^\s]+\.[^\s]+", url) else None


def _date_pair(start: str | None, end: str | None, warnings: list[str], label: str) -> tuple[date | None, date | None]:
    s, e = parse_partial_date(start), parse_partial_date(end)
    if s and e and e < s:
        warnings.append(f"Dropped inconsistent dates for {label}")
        return None, None
    return s, e


def _bump(counter: dict[str, int], key: str) -> None:
    counter[key] = counter.get(key, 0) + 1


def import_extraction(
    db: AsyncSession, profile: CandidateProfile, resume_id: uuid.UUID, extraction: ResumeExtraction
) -> ImportSummary:
    summary = ImportSummary()
    base = {"profile_id": profile.id, "source": DataSource.RESUME, "is_verified": False,
            "source_resume_id": resume_id}
    unverified = list(profile.unverified_fields or [])

    # ---- scalar profile fields: fill gaps only
    for src, column in PROFILE_FIELD_MAP.items():
        value = getattr(extraction.profile, src)
        if value in (None, ""):
            continue
        if column in URL_FIELDS:
            value = _clean_url(value)
        elif column == "phone" and not PHONE_OK.match(value):
            value = None
        elif column == "contact_email" and not EMAIL_OK.match(value):
            value = None
        if value is None:
            continue
        current = getattr(profile, column)
        if current in (None, ""):
            setattr(profile, column, value)
            summary.profile_fields_filled.append(column)
            if column not in unverified:
                unverified.append(column)
        elif str(current).strip().lower() != str(value).strip().lower():
            summary.conflicts.append(FieldConflict(field=column, current_value=current, resume_value=value))
    profile.unverified_fields = unverified

    # ---- skills
    existing_skills = {s.normalized_name for s in profile.skills}
    for skill in extraction.skills:
        key = skill.name.strip().lower()
        if key in existing_skills:
            _bump(summary.skipped_duplicates, "skills")
            continue
        existing_skills.add(key)
        db.add(CandidateSkill(**base, name=skill.name.strip(), normalized_name=key,
                              years_experience=skill.years_experience))
        _bump(summary.created, "skills")

    # ---- experience
    existing_exp = {(e.company.lower(), e.title.lower()) for e in profile.experience}
    for exp in extraction.experience:
        key = (exp.company.lower(), exp.title.lower())
        if key in existing_exp:
            _bump(summary.skipped_duplicates, "experience")
            continue
        existing_exp.add(key)
        start, end = _date_pair(exp.start_date, exp.end_date, summary.warnings, f"{exp.title} at {exp.company}")
        is_current = exp.is_current or (exp.end_date or "").strip().lower() in {"present", "current", "till date"}
        db.add(Experience(**base, company=exp.company, title=exp.title, location=exp.location,
                          start_date=start, end_date=None if is_current else end, is_current=is_current,
                          description=exp.description, achievements=list(exp.achievements),
                          technologies=list(dict.fromkeys(exp.technologies))))
        _bump(summary.created, "experience")

    # ---- education
    existing_edu = {(e.institution.lower(), e.degree.lower()) for e in profile.education}
    for edu in extraction.education:
        key = (edu.institution.lower(), edu.degree.lower())
        if key in existing_edu:
            _bump(summary.skipped_duplicates, "education")
            continue
        existing_edu.add(key)
        start, end = _date_pair(edu.start_date, edu.end_date, summary.warnings, edu.institution)
        db.add(Education(**base, institution=edu.institution, degree=edu.degree,
                         field_of_study=edu.field_of_study, start_date=start, end_date=end, grade=edu.grade))
        _bump(summary.created, "education")

    # ---- certifications
    existing_certs = {c.name.lower() for c in profile.certifications}
    for cert in extraction.certifications:
        if cert.name.lower() in existing_certs:
            _bump(summary.skipped_duplicates, "certifications")
            continue
        existing_certs.add(cert.name.lower())
        db.add(Certification(**base, name=cert.name, issuer=cert.issuer,
                             issue_date=parse_partial_date(cert.issue_date)))
        _bump(summary.created, "certifications")

    # ---- projects
    existing_projects = {p.name.lower() for p in profile.projects}
    for proj in extraction.projects:
        if proj.name.lower() in existing_projects:
            _bump(summary.skipped_duplicates, "projects")
            continue
        existing_projects.add(proj.name.lower())
        db.add(Project(**base, name=proj.name, description=proj.description,
                       technologies=list(dict.fromkeys(proj.technologies)), url=_clean_url(proj.url)))
        _bump(summary.created, "projects")

    if summary.created or summary.profile_fields_filled:
        invalidate_verification(profile)
    return summary
