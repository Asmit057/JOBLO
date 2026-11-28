import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.automation.decision import Outcome


class UsageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date = Field(description="Today in your timezone")
    timezone: str
    submitted_today: int
    automatic_today: int
    approved_today: int
    daily_limit: int | None = Field(description="null = your daily limit is switched off")
    hard_cap: int = Field(description="Responsible-use ceiling that always applies")
    remaining: int
    per_company_limit: int | None
    per_company_today: dict[str, int]


class DecisionOut(BaseModel):
    outcome: Outcome
    reasons: list[str]
    blockers: list[str] = []
    approval_reasons: list[str] = []


class QueueItem(BaseModel):
    job_id: uuid.UUID
    title: str
    company_name: str
    location: str | None
    source_key: str
    apply_channel: str
    original_url: str
    match_score: int | None
    confidence: str | None
    outcome: Outcome
    when: str | None = Field(description="For AUTO_APPLY: 'today' or why it waits")
    reasons: list[str]


class QueuePreview(BaseModel):
    approval_mode: str
    filtering_enabled: bool
    minimum_match_score: int
    automation_paused: bool
    usage: UsageOut
    summary: dict[str, int]
    blocked_reasons: dict[str, int]
    total_considered: int
    items: list[QueueItem]
    note: str = "Dry run only: nothing is submitted. The auto-apply engine (Phase 7) follows exactly these decisions."


class ReadinessCheck(BaseModel):
    key: str
    level: str = Field(description="ok / blocker / warning / info")
    message: str


class Readiness(BaseModel):
    ready_for_auto_apply: bool
    approval_mode: str
    checks: list[ReadinessCheck]


class SettingsHistoryItem(BaseModel):
    action: str
    details: dict[str, Any]
    created_at: datetime
