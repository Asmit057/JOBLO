"""Application tracking: manual status updates, history, stats, dashboard, inbox-based suggestions."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field, model_validator

from app.applications.router import _detail, _get_app
from app.applications.schemas import ApplicationDetail
from app.apply_engine import runner
from app.core.audit import record_audit
from app.core.dependencies import CurrentUser, DBSession
from app.database.models.applications import ApplicationStatus
from app.notifications.service import dispatch_email
from app.tracking import inbox, service

router = APIRouter(tags=["Application Tracking"])


class StatusUpdate(BaseModel):
    status: ApplicationStatus
    interview_at: datetime | None = Field(default=None, description="For INTERVIEW_SCHEDULED")
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _interview(self) -> "StatusUpdate":
        if self.interview_at is not None and self.status != ApplicationStatus.INTERVIEW_SCHEDULED:
            raise ValueError("interview_at only applies to INTERVIEW_SCHEDULED")
        return self


class NotesUpdate(BaseModel):
    notes: str | None = Field(default=None, max_length=5000)


@router.get("/applications/stats", summary="Counts by status, confirmed vs self-reported, sources, response rate")
async def stats(user: CurrentUser, db: DBSession) -> dict[str, Any]:
    return await service.application_stats(db, user.id)


@router.get("/dashboard", summary="Dashboard numbers: jobs, matches, applications, interviews, offers")
async def dashboard(user: CurrentUser, db: DBSession) -> dict[str, Any]:
    return await service.dashboard(db, user.id)


@router.post("/applications/inbox-scan",
             summary="Read recent company replies (read-only) and suggest status updates for you to accept")
async def inbox_scan(user: CurrentUser, db: DBSession, request: Request) -> dict[str, Any]:
    result = await inbox.scan_inbox(db, user.id)
    record_audit(db, action="applications.inbox_scan", user_id=user.id, details=result, request=request)
    await db.commit()
    result["notifications"] = await dispatch_email(db, user.id)
    await db.commit()
    return result


@router.patch("/applications/{app_id}/status", response_model=ApplicationDetail,
              summary="Update the status after submission (shortlisted, interview, rejected, offer)")
async def update_status(app_id: uuid.UUID, payload: StatusUpdate, user: CurrentUser, db: DBSession,
                        request: Request) -> ApplicationDetail:
    app = await _get_app(db, user.id, app_id)
    ok, reason = service.can_set_manually(ApplicationStatus(app.status), payload.status)
    if not ok:
        raise HTTPException(status.HTTP_409_CONFLICT, reason)
    if payload.status == ApplicationStatus.INTERVIEW_SCHEDULED:
        app.interview_at = payload.interview_at
    message = f"Set to {payload.status.value} by you" + (f": {payload.note}" if payload.note else "")
    await runner.set_status(db, app, payload.status, message, actor="user")
    if app.suggested_status == payload.status.value:
        app.suggested_status = app.suggestion_reason = None
    record_audit(db, action="applications.status", user_id=user.id, entity_type="application", entity_id=app.id,
                 details={"status": payload.status}, request=request)
    await db.commit()
    return await _detail(db, app)


@router.get("/applications/{app_id}/history", summary="Status timeline (who changed what, and when)")
async def status_history(app_id: uuid.UUID, user: CurrentUser, db: DBSession) -> list[dict[str, Any]]:
    app = await _get_app(db, user.id, app_id)
    return await service.history(db, app.id)


@router.put("/applications/{app_id}/notes", response_model=ApplicationDetail, summary="Your private notes")
async def update_notes(app_id: uuid.UUID, payload: NotesUpdate, user: CurrentUser, db: DBSession) -> ApplicationDetail:
    app = await _get_app(db, user.id, app_id)
    app.notes = payload.notes
    await db.commit()
    return await _detail(db, app)


@router.post("/applications/{app_id}/suggestion/accept", response_model=ApplicationDetail,
             summary="Accept the status suggested from your inbox")
async def accept_suggestion(app_id: uuid.UUID, user: CurrentUser, db: DBSession,
                            request: Request) -> ApplicationDetail:
    app = await _get_app(db, user.id, app_id)
    if not app.suggested_status:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is no suggestion for this application")
    target = ApplicationStatus(app.suggested_status)
    current = ApplicationStatus(app.status)
    if current == ApplicationStatus.NEEDS_REVIEW and target == ApplicationStatus.APPLIED:
        pass  # the company's receipt email confirms the submission
    else:
        ok, reason = service.can_set_manually(current, target)
        if not ok:
            raise HTTPException(status.HTTP_409_CONFLICT, reason)
    reason_text = app.suggestion_reason or ""
    app.suggested_status = app.suggestion_reason = None
    await runner.set_status(db, app, target, f"You accepted a suggestion from your inbox: {reason_text[:300]}",
                            actor="user")
    record_audit(db, action="applications.accept_suggestion", user_id=user.id, entity_type="application",
                 entity_id=app.id, details={"status": target}, request=request)
    await db.commit()
    return await _detail(db, app)


@router.post("/applications/{app_id}/suggestion/dismiss", response_model=ApplicationDetail)
async def dismiss_suggestion(app_id: uuid.UUID, user: CurrentUser, db: DBSession) -> ApplicationDetail:
    app = await _get_app(db, user.id, app_id)
    app.suggested_status = app.suggestion_reason = None
    app.suggestion_at = datetime.now(UTC)
    await db.commit()
    return await _detail(db, app)

