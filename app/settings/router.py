"""User-controlled automation settings and job preferences (stored per user in PostgreSQL)."""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit
from app.core.dependencies import CurrentUser, DBSession
from app.database.models import JobPreference, UserJobSettings
from app.jobs.matching import recompute_totals, refresh_eligibility
from app.settings.defaults import (
    DEFAULT_USER_JOB_SETTINGS,
    default_hybrid_rules,
    default_match_weights,
    default_notification_settings,
)
from app.settings.schemas import (
    JobPreferenceOut,
    JobPreferenceUpdate,
    UserJobSettingsOut,
    UserJobSettingsUpdate,
)

settings_router = APIRouter(prefix="/settings", tags=["Auto-Apply Settings"])
preferences_router = APIRouter(prefix="/preferences", tags=["Job Preferences"])


async def _get_settings(db: AsyncSession, user_id: uuid.UUID) -> UserJobSettings:
    row = await db.scalar(select(UserJobSettings).where(UserJobSettings.user_id == user_id))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Settings not found")
    return row


async def _get_preferences(db: AsyncSession, user_id: uuid.UUID) -> JobPreference:
    row = await db.scalar(select(JobPreference).where(JobPreference.user_id == user_id))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Preferences not found")
    return row


async def _save(db: AsyncSession, row: Any, user_id: uuid.UUID, action: str, changes: dict[str, Any],
                request: Request) -> Any:
    record_audit(db, action=action, user_id=user_id, entity_type=row.__tablename__, entity_id=row.id,
                 details={"changes": {k: str(v) for k, v in changes.items()}}, request=request)
    await db.commit()
    await db.refresh(row)
    return row


@settings_router.get("", response_model=UserJobSettingsOut)
async def get_settings(user: CurrentUser, db: DBSession) -> Any:
    return await _get_settings(db, user.id)


@settings_router.patch("", response_model=UserJobSettingsOut)
async def update_settings(payload: UserJobSettingsUpdate, user: CurrentUser, db: DBSession,
                          request: Request) -> Any:
    row = await _get_settings(db, user.id)
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(row, key, value)  # hybrid_rules arrives as a plain dict (validated by HybridRules)
    await _apply_match_settings(db, row, set(changes))
    return await _save(db, row, user.id, "settings.update", changes, request)


async def _apply_match_settings(db: AsyncSession, row: UserJobSettings, changed: set[str]) -> None:
    """Subsequent matching uses the new values at once: re-weight stored scores and re-check eligibility."""
    if "match_weights" in changed:
        await recompute_totals(db, row.user_id, dict(row.match_weights))
    if changed & {"match_weights", "minimum_match_score", "job_filtering_enabled"}:
        await refresh_eligibility(db, row.user_id, row)


@settings_router.post("/automation/pause", response_model=UserJobSettingsOut)
async def pause_automation(user: CurrentUser, db: DBSession, request: Request) -> Any:
    row = await _get_settings(db, user.id)
    row.automation_paused = True
    return await _save(db, row, user.id, "settings.automation_pause", {"automation_paused": True}, request)


@settings_router.post("/automation/resume", response_model=UserJobSettingsOut)
async def resume_automation(user: CurrentUser, db: DBSession, request: Request) -> Any:
    row = await _get_settings(db, user.id)
    row.automation_paused = False
    return await _save(db, row, user.id, "settings.automation_resume", {"automation_paused": False}, request)


@settings_router.post("/reset", response_model=UserJobSettingsOut, summary="Restore the initial defaults")
async def reset_settings(user: CurrentUser, db: DBSession, request: Request) -> Any:
    row = await _get_settings(db, user.id)
    for key, value in DEFAULT_USER_JOB_SETTINGS.items():
        setattr(row, key, value)
    row.match_weights = default_match_weights()
    row.hybrid_rules = default_hybrid_rules()
    row.notification_settings = default_notification_settings()
    await _apply_match_settings(db, row, {"match_weights", "minimum_match_score", "job_filtering_enabled"})
    return await _save(db, row, user.id, "settings.reset", {}, request)


@preferences_router.get("", response_model=JobPreferenceOut)
async def get_preferences(user: CurrentUser, db: DBSession) -> Any:
    return await _get_preferences(db, user.id)


@preferences_router.patch("", response_model=JobPreferenceOut)
async def update_preferences(payload: JobPreferenceUpdate, user: CurrentUser, db: DBSession,
                             request: Request) -> Any:
    row = await _get_preferences(db, user.id)
    changes = payload.model_dump(exclude_unset=True, mode="json")
    for key, value in changes.items():
        if value is None and key not in ("min_salary",):
            raise HTTPException(422, f"{key} cannot be null")
        setattr(row, key, value)
    return await _save(db, row, user.id, "preferences.update", changes, request)
