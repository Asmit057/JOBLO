"""Automation controls: queue preview (dry run), usage against limits, readiness checklist, settings history."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.automation import service
from app.automation.limits import get_usage
from app.automation.schemas import QueuePreview, Readiness, SettingsHistoryItem, UsageOut
from app.core.dependencies import CurrentUser, DBSession
from app.database.models import AuditLog, UserJobSettings
from app.database.session import get_session_factory

router = APIRouter(tags=["Automation"])
SessionFactory = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]


@router.get("/automation/preview", response_model=QueuePreview,
            summary="Dry run: what auto-apply would do with each job right now, and why")
async def preview(user: CurrentUser, db: DBSession, limit: int = Query(50, ge=1, le=500)) -> Any:
    return await service.preview_queue(db, user.id, limit=limit)


@router.get("/automation/schedule", summary="Background tasks: when they last ran and when they run next")
async def schedule(user: CurrentUser, db: DBSession) -> Any:
    from app.scheduler.service import schedule_overview

    return await schedule_overview(db, user.id)


@router.post("/automation/schedule/{task}/run-now", summary="Run a background task for you now")
async def run_task_now(task: str, user: CurrentUser, session_factory: SessionFactory) -> Any:
    from app.scheduler.service import TASKS, run_task

    if task not in TASKS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Unknown task; use one of {', '.join(TASKS)}")
    return await run_task(session_factory, user.id, task)


@router.get("/settings/usage", response_model=UsageOut, tags=["Auto-Apply Settings"],
            summary="Applications submitted today vs your limits")
async def usage(user: CurrentUser, db: DBSession) -> Any:
    s = await db.scalar(select(UserJobSettings).where(UserJobSettings.user_id == user.id))
    return await get_usage(db, s)  # type: ignore[arg-type]


@router.get("/settings/readiness", response_model=Readiness, tags=["Auto-Apply Settings"],
            summary="Checklist of what auto-apply needs before it can run")
async def readiness(user: CurrentUser, db: DBSession) -> Any:
    return await service.readiness(db, user.id)


@router.get("/settings/history", response_model=list[SettingsHistoryItem], tags=["Auto-Apply Settings"],
            summary="Your recent settings, preference and source changes")
async def history(user: CurrentUser, db: DBSession, limit: int = Query(50, ge=1, le=200)) -> Any:
    stmt = (select(AuditLog).where(AuditLog.user_id == user.id, or_(
        AuditLog.action.like("settings.%"), AuditLog.action.like("preferences.%"), AuditLog.action.like("sources.%")))
        .order_by(AuditLog.created_at.desc()).limit(limit))
    return [SettingsHistoryItem(action=a.action, details=a.details, created_at=a.created_at)
            for a in (await db.scalars(stmt)).all()]
