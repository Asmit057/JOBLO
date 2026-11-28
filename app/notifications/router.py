import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update

from app.core.dependencies import CurrentUser, DBSession
from app.database.models import Notification, NotificationType
from app.notifications import service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: NotificationType
    title: str
    body: str
    data: dict[str, Any]
    created_at: datetime
    read_at: datetime | None
    emailed_at: datetime | None
    email_status: str | None


@router.get("", response_model=list[NotificationOut])
async def list_notifications(user: CurrentUser, db: DBSession, unread_only: bool = False,
                             type_: NotificationType | None = Query(None, alias="type"),
                             limit: int = Query(50, ge=1, le=200)) -> Any:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    if type_ is not None:
        stmt = stmt.where(Notification.type == type_)
    return (await db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit))).all()


@router.get("/unread-count")
async def unread_count(user: CurrentUser, db: DBSession) -> dict[str, int]:
    n = await db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_(None)))
    return {"unread": int(n or 0)}


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def mark_read(notification_id: uuid.UUID, user: CurrentUser, db: DBSession) -> Any:
    note = await db.scalar(select(Notification).where(Notification.id == notification_id,
                                                      Notification.user_id == user.id))
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    note.read_at = note.read_at or datetime.now(UTC)
    await db.commit()
    return note


@router.post("/read-all")
async def mark_all_read(user: CurrentUser, db: DBSession) -> dict[str, int]:
    result = await db.execute(update(Notification).where(Notification.user_id == user.id,
                                                         Notification.read_at.is_(None))
                              .values(read_at=datetime.now(UTC)))
    await db.commit()
    return {"marked": result.rowcount or 0}


@router.post("/daily-summary", summary="Build today's summary now and email it (also run by the scheduler)")
async def daily_summary(user: CurrentUser, db: DBSession) -> dict[str, Any]:
    note = await service.build_daily_summary(db, user.id)
    await db.commit()
    emailed = await service.dispatch_email(db, user.id)
    await db.commit()
    return {"created": note is not None, "notification": NotificationOut.model_validate(note) if note else None,
            "email": emailed}


@router.post("/dispatch", summary="Email any notifications that haven't been emailed yet")
async def dispatch(user: CurrentUser, db: DBSession) -> dict[str, Any]:
    result = await service.dispatch_email(db, user.id)
    await db.commit()
    return result


@router.post("/test-email", summary="Send yourself a test notification email")
async def test_email(user: CurrentUser, db: DBSession) -> dict[str, Any]:
    await service.notify(db, user.id, NotificationType.STATUS_UPDATE, "Test notification",
                         "If you can read this, JOBLO email notifications work.",
                         dedup_key=f"test:{uuid.uuid4().hex}")
    await db.commit()
    result = await service.dispatch_email(db, user.id)
    await db.commit()
    return result
