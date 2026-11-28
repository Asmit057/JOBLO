"""Phase 5: approval modes, HYBRID rules, limits, duplicates, readiness — the decisions auto-apply will follow."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import respx
from httpx import AsyncClient
from sqlalchemy import select, update

from app.automation.decision import DecisionInput, Outcome, decide
from app.automation.limits import local_today, record_submission
from app.database.models import Job, JobMatch, UserJobSettings
from app.database.models.enums import ApplyChannel, MatchStatus
from tests.conftest import API
from tests.test_discovery import discover, mock_boards
from tests.test_matching_api import setup_profile
from tests.test_resumes import PDF_BYTES

BASE = DecisionInput(
    approval_mode="AUTO", auto_apply_enabled=True, automation_paused=False, job_filtering_enabled=False,
    minimum_match_score=60, hybrid_min_score=80, hybrid_rules={"min_confidence": "MEDIUM", "approval_channels": [],
                                                               "approval_companies": [],
                                                               "approval_if_missing_required_skills": True,
                                                               "approval_if_remote_abroad": True},
    require_approval_low_confidence=True, resume_mode="SAME_RESUME", profile_verified=True, has_primary_resume=True,
    source_auto_apply_enabled=True, job_status="ACTIVE", apply_channel="ATS_FORM", source_key="greenhouse",
    company="Acme", match_status="MATCHED", match_score=85, confidence="HIGH",
)


def test_decision_rules() -> None:
    assert decide(BASE).outcome == Outcome.AUTO_APPLY

    blocked = {
        "closed": replace(BASE, job_status="CLOSED"),
        "dismissed": replace(BASE, match_status="DISMISSED"),
        "applied": replace(BASE, match_status="APPLIED"),
        "unscored": replace(BASE, match_score=None),
        "below": replace(BASE, match_status="DISCOVERED", match_score=40, job_filtering_enabled=True),
        "duplicate": replace(BASE, duplicate_of="applied to Acme - Backend Engineer (2026-11-01)"),
        "paused": replace(BASE, automation_paused=True),
        "unverified": replace(BASE, profile_verified=False),
        "no resume": replace(BASE, has_primary_resume=False),
    }
    for name, d in blocked.items():
        result = decide(d)
        assert result.outcome == Outcome.BLOCKED and result.blockers, name
    assert "Below your minimum match score (40 < 60)" in decide(blocked["below"]).blockers

    # Sites that don't allow automation are always user-assisted (even in AUTO mode).
    assert decide(replace(BASE, apply_channel="ASSIST")).outcome == Outcome.USER_ASSISTED

    approval = {
        "semi": replace(BASE, approval_mode="SEMI_AUTO"),
        "master off": replace(BASE, auto_apply_enabled=False),
        "source off": replace(BASE, source_auto_apply_enabled=False),
        "low confidence": replace(BASE, confidence="LOW"),
        "failed before": replace(BASE, match_status="APPLICATION_FAILED"),
    }
    for name, d in approval.items():
        assert decide(d).outcome == Outcome.NEEDS_APPROVAL, name
    assert decide(replace(BASE, confidence="LOW", require_approval_low_confidence=False)).outcome == Outcome.AUTO_APPLY


def test_hybrid_rules_report_every_reason() -> None:
    hybrid = replace(BASE, approval_mode="HYBRID")
    assert decide(hybrid).outcome == Outcome.AUTO_APPLY
    result = decide(replace(hybrid, match_score=70, confidence="MEDIUM", missing_skills=["Kafka"],
                            location_fit="REMOTE_ABROAD", apply_channel="EMAIL", company="Initech Pvt Ltd",
                            hybrid_rules={**BASE.hybrid_rules, "min_confidence": "HIGH",
                                          "approval_channels": ["EMAIL"], "approval_companies": ["initech"]}))
    assert result.outcome == Outcome.NEEDS_APPROVAL
    text = " | ".join(result.approval_reasons)
    for expected in ("below your auto-apply score of 80", "Confidence MEDIUM is below HIGH", "every email application",
                     "every application to Initech", "Missing required skills: Kafka", "another country"):
        assert expected in text, expected
    relaxed = replace(hybrid, missing_skills=["Kafka"], location_fit="REMOTE_ABROAD",
                      hybrid_rules={**BASE.hybrid_rules, "approval_if_missing_required_skills": False,
                                    "approval_if_remote_abroad": False})
    assert decide(relaxed).outcome == Outcome.AUTO_APPLY


def test_local_day_follows_timezone() -> None:
    late_utc = datetime(2026, 11, 28, 20, 0, tzinfo=UTC)  # 01:30 next day in India
    assert str(local_today("Asia/Kolkata", late_utc)) == "2026-11-29"
    assert str(local_today("America/New_York", late_utc)) == "2026-11-28"


# ---------------------------------------------------------------- API
BOARD = {"jobs": [
    {"id": 1, "title": "Senior Backend Engineer", "location": {"name": "Bengaluru, India"},
     "absolute_url": "https://job-boards.greenhouse.io/gitlab/jobs/1",
     "content": "Requirements: 3-5 years of experience. Python, FastAPI, PostgreSQL.", "first_published": "2026-11-25T10:00:00Z"},
    {"id": 2, "title": "Senior Backend Engineer II", "location": {"name": "Bengaluru, India"},
     "absolute_url": "https://job-boards.greenhouse.io/gitlab/jobs/2",
     "content": "Requirements: 3-5 years of experience. Python, FastAPI, PostgreSQL. Kafka.", "first_published": "2026-11-24T10:00:00Z"},
    {"id": 3, "title": "Platform Engineer", "location": {"name": "Remote - US"},
     "absolute_url": "https://job-boards.greenhouse.io/gitlab/jobs/3",
     "content": "Python, Kubernetes, Terraform. 3+ years of experience.", "first_published": "2026-11-23T10:00:00Z"},
    {"id": 4, "title": "Regional Sales Director", "location": {"name": "Mumbai, India"},
     "absolute_url": "https://job-boards.greenhouse.io/gitlab/jobs/4",
     "content": "Own enterprise sales. 10+ years of experience in sales.", "first_published": "2026-11-22T10:00:00Z"},
]}


async def ready_user(client: AsyncClient, headers: dict[str, str]) -> None:
    await setup_profile(client, headers)
    assert (await client.post(f"{API}/profile/verify", headers=headers)).status_code == 200
    assert (await client.post(f"{API}/resumes", headers=headers, files={"file": ("cv.pdf", PDF_BYTES)})).status_code == 201
    with respx.mock:
        mock_boards(gh={"gitlab": BOARD})
        await discover(client, headers, "greenhouse")


async def preview(client: AsyncClient, headers: dict[str, str]) -> dict[str, Any]:
    r = await client.get(f"{API}/automation/preview", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def outcomes(p: dict[str, Any]) -> dict[str, tuple[str, str | None]]:
    return {i["title"]: (i["outcome"], i["when"]) for i in p["items"]}


async def test_readiness_and_preview_before_setup(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = (await client.get(f"{API}/settings/readiness", headers=auth_headers)).json()
    assert r["ready_for_auto_apply"] is False
    levels = {c["key"]: c["level"] for c in r["checks"]}
    assert levels["profile_verified"] == "blocker" and levels["resume"] == "blocker"
    assert levels["filtering"] == "warning"  # AUTO + filtering off is flagged

    await setup_profile(client, auth_headers)  # scored, but not verified and no resume yet
    with respx.mock:
        mock_boards(gh={"gitlab": BOARD})
        await discover(client, auth_headers, "greenhouse")
    p = await preview(client, auth_headers)
    assert p["summary"]["blocked"] == 4 and p["summary"]["auto_apply_today"] == 0
    assert any("Verify your profile" in r for r in p["items"][0]["reasons"])


async def test_auto_mode_preview_limits_and_duplicates(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    await ready_user(client, auth_headers)
    assert (await client.get(f"{API}/settings/readiness", headers=auth_headers)).json()["ready_for_auto_apply"] is True

    p = await preview(client, auth_headers)
    o = outcomes(p)
    assert o["Senior Backend Engineer"] == ("AUTO_APPLY", "today")
    # The near-identical lower-scored role is blocked as a duplicate of the first.
    assert o["Senior Backend Engineer II"][0] == "BLOCKED"
    item = next(i for i in p["items"] if i["title"] == "Senior Backend Engineer II")
    assert "same role as a higher-scored job" in item["reasons"][0]
    # Filtering is OFF by default, so even the unrelated sales role would be submitted (readiness warns about it).
    assert o["Regional Sales Director"][0] == "AUTO_APPLY"

    # Turn filtering on: low scores are blocked with the reason.
    await client.patch(f"{API}/settings", headers=auth_headers, json={"job_filtering_enabled": True,
                                                                      "minimum_match_score": 60})
    o = outcomes(await preview(client, auth_headers))
    assert o["Regional Sales Director"][0] == "BLOCKED"

    # Per-company cap of 1: only the best GitLab job goes today.
    await client.patch(f"{API}/settings", headers=auth_headers, json={"per_company_daily_limit": 1,
                                                                      "require_approval_low_confidence": False})
    p = await preview(client, auth_headers)
    o = outcomes(p)
    assert o["Senior Backend Engineer"] == ("AUTO_APPLY", "today")
    assert o["Platform Engineer"][0] == "AUTO_APPLY" and "per-company limit" in o["Platform Engineer"][1]

    # Daily limit applies across companies; null per-company limit means no per-company cap.
    await client.patch(f"{API}/settings", headers=auth_headers, json={"per_company_daily_limit": None,
                                                                      "daily_application_limit": 1})
    p = await preview(client, auth_headers)
    assert p["summary"]["auto_apply_today"] == 1 and p["summary"]["auto_apply_later"] >= 1
    assert p["usage"]["remaining"] == 1 and p["usage"]["daily_limit"] == 1


async def test_hybrid_semi_source_and_pause(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    await ready_user(client, auth_headers)
    await client.patch(f"{API}/settings", headers=auth_headers, json={"approval_mode": "HYBRID",
                                                                      "hybrid_auto_apply_min_score": 99})
    p = await preview(client, auth_headers)
    backend = next(i for i in p["items"] if i["title"] == "Senior Backend Engineer")
    assert backend["match_score"] == 100 and backend["outcome"] == "AUTO_APPLY"  # 100 >= 99: passes every rule
    assert "Passes all your HYBRID rules" in backend["reasons"][0]
    platform = next(i for i in p["items"] if i["title"] == "Platform Engineer")
    assert platform["outcome"] == "NEEDS_APPROVAL"
    assert any("auto-apply score of 99" in r for r in platform["reasons"])
    assert any("another country" in r for r in platform["reasons"])

    await client.patch(f"{API}/settings", headers=auth_headers, json={"approval_mode": "SEMI_AUTO"})
    p = await preview(client, auth_headers)
    assert p["summary"]["auto_apply_today"] == 0 and p["summary"]["needs_approval"] >= 2

    await client.patch(f"{API}/settings", headers=auth_headers, json={"approval_mode": "AUTO"})
    r = await client.patch(f"{API}/sources/greenhouse", headers=auth_headers, json={"auto_apply_enabled": False})
    assert r.status_code == 200 and r.json()["auto_apply_enabled"] is False and r.json()["enabled"] is True
    o = outcomes(await preview(client, auth_headers))
    assert o["Senior Backend Engineer"][0] == "NEEDS_APPROVAL"
    assert (await client.patch(f"{API}/sources/greenhouse", headers=auth_headers, json={})).status_code == 422

    await client.post(f"{API}/settings/automation/pause", headers=auth_headers)
    p = await preview(client, auth_headers)
    assert p["automation_paused"] is True and p["summary"]["auto_apply_today"] == 0
    assert any("paused" in r for r in p["items"][0]["reasons"])


async def test_previous_applications_block_duplicates(client: AsyncClient, auth_headers: dict[str, str],
                                                      session_factory) -> None:  # noqa: ANN001
    await ready_user(client, auth_headers)
    async with session_factory() as s:
        job = await s.scalar(select(Job).where(Job.title == "Senior Backend Engineer"))
        await s.execute(update(JobMatch).where(JobMatch.job_id == job.id).values(status=MatchStatus.APPLIED))
        await s.commit()
    p = await preview(client, auth_headers)
    item = next(i for i in p["items"] if i["title"] == "Senior Backend Engineer II")
    assert item["outcome"] == "BLOCKED" and item["reasons"][0].startswith("Duplicate: applied to GitLab")

    await client.patch(f"{API}/settings", headers=auth_headers, json={"duplicate_prevention": False})
    o = outcomes(await preview(client, auth_headers))
    assert o["Senior Backend Engineer II"][0] in ("AUTO_APPLY", "NEEDS_APPROVAL")

    # Job detail shows the same decision.
    detail = (await client.get(f"{API}/jobs/{item['job_id']}", headers=auth_headers)).json()
    assert detail["automation"]["outcome"] in ("AUTO_APPLY", "NEEDS_APPROVAL")

    # A user-assisted job (e.g. from LinkedIn alerts) is never auto-applied.
    async with session_factory() as s:
        await s.execute(update(Job).where(Job.title == "Platform Engineer").values(apply_channel=ApplyChannel.ASSIST))
        await s.commit()
    assert outcomes(await preview(client, auth_headers))["Platform Engineer"][0] == "USER_ASSISTED"


async def test_usage_counters_and_timezone(client: AsyncClient, auth_headers: dict[str, str], session_factory) -> None:  # noqa: ANN001
    u = (await client.get(f"{API}/settings/usage", headers=auth_headers)).json()
    assert u["submitted_today"] == 0 and u["remaining"] == 50 and u["timezone"] == "Asia/Kolkata"
    me = (await client.get(f"{API}/users/me", headers=auth_headers)).json()
    async with session_factory() as s:
        row = await s.scalar(select(UserJobSettings).where(UserJobSettings.user_id == uuid.UUID(me["id"])))
        await record_submission(s, row, "GitLab Inc.", automatic=True)
        await record_submission(s, row, "GitLab", automatic=False)
        await s.commit()
    u = (await client.get(f"{API}/settings/usage", headers=auth_headers)).json()
    assert (u["submitted_today"], u["automatic_today"], u["approved_today"], u["remaining"]) == (2, 1, 1, 48)
    assert u["per_company_today"] == {"gitlab": 2}

    await client.patch(f"{API}/settings", headers=auth_headers, json={"daily_limit_enabled": False})
    u = (await client.get(f"{API}/settings/usage", headers=auth_headers)).json()
    assert u["daily_limit"] is None and u["remaining"] == u["hard_cap"] - 2  # responsible-use ceiling


async def test_settings_validation_reset_and_history(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    s = (await client.get(f"{API}/settings", headers=auth_headers)).json()
    assert s["auto_apply_enabled"] is True and s["require_approval_low_confidence"] is True
    assert s["per_company_daily_limit"] == 3 and s["timezone"] == "Asia/Kolkata"
    assert s["hybrid_rules"]["min_confidence"] == "MEDIUM"

    for bad in ({"timezone": "Mars/Base"}, {"hybrid_rules": {"min_confidence": "SUPER"}},
                {"hybrid_rules": {"approval_channels": ["FAX"]}}, {"hybrid_rules": {"unknown_rule": True}},
                {"per_company_daily_limit": 0}, {"auto_apply_enabled": None}):
        assert (await client.patch(f"{API}/settings", headers=auth_headers, json=bad)).status_code == 422, bad

    r = await client.patch(f"{API}/settings", headers=auth_headers, json={
        "timezone": "Europe/Berlin", "auto_apply_enabled": False,
        "hybrid_rules": {"min_confidence": "HIGH", "approval_companies": ["Stripe", "stripe "]}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["timezone"] == "Europe/Berlin" and body["hybrid_rules"]["approval_companies"] == ["Stripe"]
    assert body["hybrid_rules"]["approval_if_remote_abroad"] is True  # unspecified rules keep their defaults

    reset = (await client.post(f"{API}/settings/reset", headers=auth_headers)).json()
    assert reset["auto_apply_enabled"] is True and reset["hybrid_rules"]["min_confidence"] == "MEDIUM"

    history = (await client.get(f"{API}/settings/history", headers=auth_headers)).json()
    assert [h["action"] for h in history][:2] == ["settings.reset", "settings.update"]
