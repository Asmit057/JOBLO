"""Tracking after submission: manual status updates, history, statistics and the dashboard."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.automation.limits import get_usage
from app.database.models import Notification, UserJobSettings
from app.database.models.applications import Application, ApplicationLog, ApplicationStatus, ConfirmationType

# Statuses you set yourself once an application is in (from what the company tells you).
POST_SUBMISSION = (ApplicationStatus.APPLIED, ApplicationStatus.SHORTLISTED, ApplicationStatus.INTERVIEW_SCHEDULED,
                   ApplicationStatus.REJECTED, ApplicationStatus.OFFER_RECEIVED)
PENDING = (ApplicationStatus.PENDING_APPROVAL, ApplicationStatus.NEEDS_INPUT, ApplicationStatus.READY_TO_APPLY,
           ApplicationStatus.ASSISTED, ApplicationStatus.NEEDS_REVIEW, ApplicationStatus.SUBMITTING)


def can_set_manually(current: ApplicationStatus, target: ApplicationStatus) -> tuple[bool, str | None]:
    if target not in POST_SUBMISSION:
        return False, ("Only APPLIED, SHORTLISTED, INTERVIEW_SCHEDULED, REJECTED or OFFER_RECEIVED can be set here; "
                       "use approve / reject / mark-submitted for earlier steps")
    if current not in POST_SUBMISSION:
        return False, "Set this once the application is submitted (mark it as submitted first)"
    if current == target:
        return False, f"Already {target}"
    return True, None


async def history(db: AsyncSession, app_id: uuid.UUID) -> list[dict[str, Any]]:
    logs = (await db.scalars(select(ApplicationLog).where(ApplicationLog.application_id == app_id,
                                                          ApplicationLog.event.like("status.%"))
                             .order_by(ApplicationLog.created_at))).all()
    return [{"status": entry.event.removeprefix("status.").upper(), "at": entry.created_at, "message": entry.message,
             "by": (entry.details or {}).get("actor", "system")} for entry in logs]


async def application_stats(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    rows = (await db.execute(select(Application.status, func.count()).where(Application.user_id == user_id)
                             .group_by(Application.status))).all()
    by_status = {str(s): int(n) for s, n in rows}
    confirmed = int(await db.scalar(select(func.count()).select_from(Application).where(
        Application.user_id == user_id,
        Application.confirmation_type.in_((ConfirmationType.PAGE, ConfirmationType.EMAIL_SENT)))) or 0)
    manual = int(await db.scalar(select(func.count()).select_from(Application).where(
        Application.user_id == user_id, Application.confirmation_type == ConfirmationType.MANUAL)) or 0)
    by_source = {s: int(n) for s, n in (await db.execute(
        select(Application.source_key, func.count()).where(Application.user_id == user_id,
                                                           Application.submitted_at.is_not(None))
        .group_by(Application.source_key))).all()}
    by_channel = {str(c): int(n) for c, n in (await db.execute(
        select(Application.channel, func.count()).where(Application.user_id == user_id,
                                                        Application.submitted_at.is_not(None))
        .group_by(Application.channel))).all()}
    week = int(await db.scalar(select(func.count()).select_from(Application).where(
        Application.user_id == user_id, Application.submitted_at >= datetime.now(UTC) - timedelta(days=7))) or 0)
    submitted = sum(by_status.get(s.value, 0) for s in POST_SUBMISSION)
    responded = sum(by_status.get(s.value, 0) for s in POST_SUBMISSION if s != ApplicationStatus.APPLIED)
    return {
        "by_status": by_status, "submitted": submitted, "confirmed_by_system": confirmed, "reported_by_you": manual,
        "submitted_last_7_days": week, "by_source": by_source, "by_channel": by_channel,
        "response_rate": round(100 * responded / submitted, 1) if submitted else None,
    }


async def dashboard(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """The dashboard numbers from the spec, in one call."""
    from app.database.models import User
    from app.jobs.router import job_stats  # job-side numbers already computed there

    user = await db.get(User, user_id)
    jobs = await job_stats(user, db)  # type: ignore[arg-type]
    counts = (await db.execute(select(
        func.sum(case((Application.status.in_(POST_SUBMISSION), 1), else_=0)),
        func.sum(case((Application.status.in_(PENDING), 1), else_=0)),
        func.sum(case((Application.status == ApplicationStatus.APPLICATION_FAILED, 1), else_=0)),
        func.sum(case((Application.status == ApplicationStatus.INTERVIEW_SCHEDULED, 1), else_=0)),
        func.sum(case((Application.status == ApplicationStatus.OFFER_RECEIVED, 1), else_=0)),
    ).where(Application.user_id == user_id))).one()
    submitted, pending, failed, interviews, offers = (int(v or 0) for v in counts)
    s = await db.scalar(select(UserJobSettings).where(UserJobSettings.user_id == user_id))
    unread = int(await db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == user_id, Notification.read_at.is_(None))) or 0)
    return {
        "total_jobs_discovered": jobs.total_discovered,
        "jobs_matching_preferences": jobs.matching_preferences,
        "jobs_above_threshold": jobs.above_threshold,
        "applications_submitted": submitted,
        "pending_applications": pending,
        "application_failures": failed,
        "interviews": interviews,
        "offers": offers,
        "unread_notifications": unread,
        "today": await get_usage(db, s) if s else None,
    }
