"""What would auto-apply do with this job, and why? (A pure function: easy to test and to explain.)

Outcomes
  AUTO_APPLY      submitted automatically (subject to today's limits)
  NEEDS_APPROVAL  prepared, then waits for your OK
  USER_ASSISTED   the site doesn't allow automated applications: you apply via the original link
  BLOCKED         can't proceed; `reasons` says what to fix

Order of checks: hard blocks -> channel -> readiness -> approval rules (mode, master switch, source, safety,
HYBRID rules). Every triggered rule is reported, not just the first.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.database.models.enums import ApplyChannel, ApprovalMode, JobStatus, MatchStatus, ResumeMode
from app.jobs.dedup import normalize_company

CONFIDENCE_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}


class Outcome(StrEnum):
    AUTO_APPLY = "AUTO_APPLY"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"
    USER_ASSISTED = "USER_ASSISTED"
    BLOCKED = "BLOCKED"


@dataclass
class DecisionInput:
    # settings
    approval_mode: str
    auto_apply_enabled: bool
    automation_paused: bool
    job_filtering_enabled: bool
    minimum_match_score: int
    hybrid_min_score: int
    hybrid_rules: dict[str, Any]
    require_approval_low_confidence: bool
    resume_mode: str
    # readiness
    profile_verified: bool
    has_primary_resume: bool
    source_auto_apply_enabled: bool
    # job + match
    job_status: str
    apply_channel: str
    source_key: str
    company: str
    match_status: str
    match_score: int | None
    confidence: str | None
    missing_skills: list[str] = field(default_factory=list)
    location_fit: str | None = None
    duplicate_of: str | None = None   # description of an earlier application/queued job for the same role


@dataclass
class Decision:
    outcome: Outcome
    reasons: list[str]
    blockers: list[str] = field(default_factory=list)
    approval_reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"outcome": self.outcome.value, "reasons": self.reasons, "blockers": self.blockers,
                "approval_reasons": self.approval_reasons}


def decide(d: DecisionInput) -> Decision:
    blockers: list[str] = []

    # 1. Hard blocks that apply to every channel.
    if d.job_status != JobStatus.ACTIVE:
        blockers.append("The job is closed")
    if d.match_status == MatchStatus.DISMISSED:
        blockers.append("You dismissed this job")
    elif d.match_status == MatchStatus.APPLIED:
        blockers.append("You already applied to this job")
    elif d.match_score is None:
        blockers.append("Not scored yet")
    elif d.match_status == MatchStatus.DISCOVERED:
        if d.job_filtering_enabled and d.match_score < d.minimum_match_score:
            blockers.append(f"Below your minimum match score ({d.match_score} < {d.minimum_match_score})")
        else:
            blockers.append("Not marked as a match yet")
    if d.duplicate_of:
        blockers.append(f"Duplicate: {d.duplicate_of}")
    if blockers:
        return Decision(Outcome.BLOCKED, blockers, blockers=blockers)

    # 2. Sites that don't permit automated applications: always user-assisted.
    if d.apply_channel == ApplyChannel.ASSIST:
        return Decision(Outcome.USER_ASSISTED, ["This site doesn't allow automated applications: open the original "
                                                "listing and apply yourself, then mark it as applied"])

    # 3. Readiness for any automated or approved submission.
    if d.automation_paused:
        blockers.append("Automation is paused: nothing is submitted until you resume it")
    if not d.profile_verified:
        blockers.append("Verify your profile first (POST /profile/verify)")
    if not d.has_primary_resume:
        blockers.append("Upload a resume first" + (" (it is sent exactly as uploaded)"
                                                   if d.resume_mode == ResumeMode.SAME_RESUME
                                                   else " (tailored versions are made from it)"))
    if blockers:
        return Decision(Outcome.BLOCKED, blockers, blockers=blockers)

    # 4. Approval rules.
    approval: list[str] = []
    if d.match_status == MatchStatus.APPLICATION_FAILED:
        approval.append("A previous attempt failed: check the error before retrying")
    if not d.auto_apply_enabled:
        approval.append("Automatic submission is switched off in your settings")
    if d.approval_mode == ApprovalMode.SEMI_AUTO:
        approval.append("Semi-automatic mode: you approve every application")
    if not d.source_auto_apply_enabled:
        approval.append(f"Auto-apply is turned off for {d.source_key}")
    if d.require_approval_low_confidence and d.confidence == "LOW":
        approval.append("The score is based on limited information (low confidence)")
    if d.approval_mode == ApprovalMode.HYBRID:
        rules = d.hybrid_rules or {}
        if (d.match_score or 0) < d.hybrid_min_score:
            approval.append(f"Score {d.match_score} is below your auto-apply score of {d.hybrid_min_score}")
        min_conf = rules.get("min_confidence", "MEDIUM")
        if CONFIDENCE_RANK.get(d.confidence or "LOW", 0) < CONFIDENCE_RANK.get(min_conf, 1):
            approval.append(f"Confidence {d.confidence or 'LOW'} is below {min_conf}")
        if d.apply_channel in (rules.get("approval_channels") or []):
            approval.append(f"You approve every {d.apply_channel.replace('_', ' ').lower()} application")
        companies = {normalize_company(c) for c in rules.get("approval_companies") or []}
        if normalize_company(d.company) in companies:
            approval.append(f"You approve every application to {d.company}")
        if rules.get("approval_if_missing_required_skills", True) and d.missing_skills:
            approval.append("Missing required skills: " + ", ".join(d.missing_skills[:5]))
        if rules.get("approval_if_remote_abroad", True) and d.location_fit == "REMOTE_ABROAD":
            approval.append("Remote role limited to another country")

    if approval:
        return Decision(Outcome.NEEDS_APPROVAL, approval, approval_reasons=approval)
    reason = ("AUTO mode" if d.approval_mode == ApprovalMode.AUTO else "Passes all your HYBRID rules")
    return Decision(Outcome.AUTO_APPLY, [f"{reason}: will be submitted automatically"])
