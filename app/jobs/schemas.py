import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.database.models.enums import (
    ApplyChannel,
    EmploymentType,
    JobStatus,
    MatchStatus,
    RunStatus,
    WorkplaceType,
)


class JobSourceLink(BaseModel):
    source_key: str
    original_url: str
    apply_channel: ApplyChannel


class JobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    company_name: str
    location: str | None
    is_remote: bool
    workplace_type: WorkplaceType
    employment_type: EmploymentType | None
    salary_min: int | None
    salary_max: int | None
    salary_currency: str | None
    salary_period: str | None
    experience_min: float | None
    experience_max: float | None
    posted_at: datetime | None
    source_key: str
    original_url: str = Field(description="Always shown: the original listing on the company/platform site")
    apply_channel: ApplyChannel
    auto_apply_supported: bool = Field(description="False = user-assisted application (open the original link)")
    status: JobStatus
    skills: list[str] = []
    match_status: MatchStatus
    match_score: int | None = Field(default=None, description="0-100; always shown, even when filtering is off")
    confidence: str | None = None
    matched_skills: list[str] = []
    missing_skills: list[str] = []
    experience_fit: str | None = None
    location_fit: str | None = None
    discovered_at: datetime
    also_on: list[JobSourceLink] = Field(default_factory=list, description="The same job on other sources")


class JobDetail(JobSummary):
    department: str | None
    description: str = Field(description="Plain text from the source (untrusted external content)")
    apply_url: str | None
    apply_email: str | None
    application_deadline: date | None
    ats_type: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    match: "MatchAnalysis | None" = None
    automation: dict[str, Any] | None = Field(
        default=None, description="What auto-apply would do with this job right now (outcome + reasons)")


class JobPage(BaseModel):
    total: int
    items: list[JobSummary]


class DiscoveryRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: RunStatus
    trigger: str
    started_at: datetime
    finished_at: datetime | None
    jobs_fetched: int
    jobs_new: int
    jobs_linked: int
    matches_scored: int = 0
    matching_error: str | None = None
    sources: dict[str, Any]
    error: str | None


class MatchStatusUpdate(BaseModel):
    status: MatchStatus = Field(description="e.g. DISMISSED to hide a job")


class MatchComponentOut(BaseModel):
    label: str
    score: float | None = Field(description="0..1, or null when there wasn't enough information (not counted)")
    summary: str
    weight: int
    points: float | None = Field(description="Points this component adds to the final score")
    details: dict[str, Any] = {}


class MatchAnalysis(BaseModel):
    score: int | None
    confidence: str | None
    explanation: str | None
    components: dict[str, MatchComponentOut]
    matched_skills: list[str]
    missing_skills: list[str]
    missing_preferred_skills: list[str]
    experience_fit: str | None
    location_fit: str | None
    education_fit: str | None
    highlights: list[str]
    gaps: list[str]
    requirements: dict[str, Any]
    scored_at: datetime | None
    filtering_enabled: bool
    minimum_match_score: int
    meets_threshold: bool | None
    eligible_for_auto_apply: bool = Field(
        description="MATCHED and the job can be applied to automatically (ATS form or email)")


class JobStats(BaseModel):
    total_discovered: int
    scored: int
    unscored: int
    matching_preferences: int = Field(description="Location and employment type fit your preferences")
    above_threshold: int = Field(description="Score >= your minimum match score (shown even if filtering is off)")
    eligible_matches: int = Field(description="MATCHED: would enter the auto-apply queue")
    eligible_auto_apply: int = Field(description="MATCHED and auto-applicable (ATS form / email)")
    user_assisted: int
    dismissed: int
    average_score: float | None
    filtering_enabled: bool
    minimum_match_score: int


class RescoreResult(BaseModel):
    scored: int
    unchanged: int
    llm_analyzed: int
    embeddings_created: int
    similarity_method: str | None
    notes: list[str]


JobDetail.model_rebuild()
