"""Background automation: decides which per-user tasks are due and runs them.

Tasks (per active user)
  discovery      every `search_interval_minutes` (your setting)       - skipped while automation is paused
  apply          every APPLY_RUN_INTERVAL_MINUTES after discovery      - skipped while paused / auto-apply off
  inbox          every INBOX_SCAN_INTERVAL_MINUTES (read-only)         - needs a connected inbox
  daily_summary  once a day after DAILY_SUMMARY_HOUR in your timezone

`tick()` is called every minute by Celery beat (Docker) or by the built-in loop (desktop). A task is *claimed* in
the database before it runs, so two schedulers (or an overlapping tick) can never run the same task twice; a claim
older than STALE_CLAIM is considered dead and can be taken over.
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.database.models import EmailIntegration, User, UserJobSettings
from app.database.models.scheduler import SchedulerState

log = logging.getLogger(__name__)
TASKS = ("discovery", "apply", "inbox", "daily_summary")
STALE_CLAIM = timedelta(hours=2)
TaskFn = Callable[[async_sessionmaker[AsyncSession], uuid.UUID], Awaitable[str]]


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


# ---------------------------------------------------------------- task implementations
async def run_discovery(session_factory: async_sessionmaker[AsyncSession], user_id: uuid.UUID) -> str:
    from app.ai_engine.embeddings import get_embedding_provider
    from app.ai_engine.provider import get_llm_provider
    from app.jobs import discovery

    async with session_factory() as db:
        run = await discovery.start_run(db, user_id, trigger="scheduled")
    if run is None:
        return "a discovery run is already in progress"
    await discovery.execute_run(session_factory, run.id, llm=get_llm_provider(), embedder=get_embedding_provider())
    async with session_factory() as db:
        from app.database.models import DiscoveryRun

        done = await db.get(DiscoveryRun, run.id)
        return f"{done.status}: {done.jobs_linked} new jobs, {done.matches_scored} scored" if done else "done"


async def run_apply(session_factory: async_sessionmaker[AsyncSession], user_id: uuid.UUID) -> str:
    from app.apply_engine import runner

    result = await runner.run_queue(session_factory, user_id)
    mode = "dry run" if result["dry_run"] else "live"
    return f"{mode}: " + (", ".join(f"{k}={v}" for k, v in result["results"].items()) or "nothing ready")


async def run_inbox(session_factory: async_sessionmaker[AsyncSession], user_id: uuid.UUID) -> str:
    from app.notifications.service import dispatch_email
    from app.tracking.inbox import scan_inbox

    async with session_factory() as db:
        result = await scan_inbox(db, user_id)
        await db.commit()
        await dispatch_email(db, user_id)
        await db.commit()
    return f"{result['status']}: {result.get('suggestions', 0)} suggestion(s)"


async def run_daily_summary(session_factory: async_sessionmaker[AsyncSession], user_id: uuid.UUID) -> str:
    from app.notifications.service import build_daily_summary, dispatch_email

    async with session_factory() as db:
        note = await build_daily_summary(db, user_id)
        await db.commit()
        await dispatch_email(db, user_id)
        await db.commit()
    return "summary created" if note else "already sent today (or disabled)"


TASK_FUNCS: dict[str, TaskFn] = {"discovery": run_discovery, "apply": run_apply, "inbox": run_inbox,
                                 "daily_summary": run_daily_summary}


# ---------------------------------------------------------------- due-ness
def is_due(task: str, state: SchedulerState | None, s: UserJobSettings, has_inbox: bool, now: datetime) -> tuple[bool, str]:
    cfg = get_settings()
    last = _aware(state.last_started_at) if state else None
    notif = s.notification_settings or {}
    if task in ("discovery", "apply") and s.automation_paused:
        return False, "automation paused"
    if task == "discovery":
        interval = timedelta(minutes=s.search_interval_minutes)
    elif task == "apply":
        # Runs even with automatic submission off: it still prepares approvals and submits what you approved.
        interval = timedelta(minutes=cfg.APPLY_RUN_INTERVAL_MINUTES)
    elif task == "inbox":
        if not has_inbox:
            return False, "no inbox connected"
        if not notif.get("inbox_tracking_enabled", True):
            return False, "inbox tracking off"
        interval = timedelta(minutes=cfg.INBOX_SCAN_INTERVAL_MINUTES)
    else:  # daily_summary
        if not notif.get("daily_summary_enabled", True):
            return False, "daily summary off"
        local = now.astimezone(ZoneInfo(s.timezone))
        if local.hour < cfg.DAILY_SUMMARY_HOUR:
            return False, f"waits until {cfg.DAILY_SUMMARY_HOUR}:00 your time"
        if last and last.astimezone(ZoneInfo(s.timezone)).date() == local.date():
            return False, "already ran today"
        return True, "due"
    if last is None or now - last >= interval:
        return True, "due"
    return False, f"next in {int((interval - (now - last)).total_seconds() // 60)} min"


async def _claim(db: AsyncSession, user_id: uuid.UUID, task: str, now: datetime) -> bool:
    """Atomically mark the task as running; False if someone else holds a fresh claim."""
    # Create the state row if missing, atomically (no rollback that could undo a concurrent claimer's work).
    dialect = db.bind.dialect.name
    insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert
    await db.execute(insert_fn(SchedulerState).values(id=uuid.uuid4(), user_id=user_id, task=task)
                     .on_conflict_do_nothing(index_elements=["user_id", "task"]))
    result = await db.execute(
        update(SchedulerState)
        .where(SchedulerState.user_id == user_id, SchedulerState.task == task,
               or_(SchedulerState.running_since.is_(None), SchedulerState.running_since < now - STALE_CLAIM))
        .values(running_since=now, last_started_at=now, last_status="RUNNING", last_message=None)
    )
    await db.commit()
    return (result.rowcount or 0) == 1


async def _finish(session_factory: async_sessionmaker[AsyncSession], user_id: uuid.UUID, task: str, status: str,
                  message: str) -> None:
    async with session_factory() as db:
        await db.execute(update(SchedulerState).where(SchedulerState.user_id == user_id, SchedulerState.task == task)
                         .values(running_since=None, last_finished_at=datetime.now(UTC), last_status=status,
                                 last_message=message[:1000]))
        await db.commit()


async def run_task(session_factory: async_sessionmaker[AsyncSession], user_id: uuid.UUID, task: str,
                   *, now: datetime | None = None, funcs: dict[str, TaskFn] | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with session_factory() as db:
        if not await _claim(db, user_id, task, now):
            return {"task": task, "status": "SKIPPED", "message": "already running"}
    try:
        message = await (funcs or TASK_FUNCS)[task](session_factory, user_id)
        status = "OK"
    except Exception as exc:  # noqa: BLE001 - one user's failure never stops the scheduler
        log.exception("Scheduled %s failed for %s", task, user_id)
        message, status = f"{type(exc).__name__}: {exc}", "FAILED"
    await _finish(session_factory, user_id, task, status, message)
    return {"task": task, "status": status, "message": message}


async def tick(session_factory: async_sessionmaker[AsyncSession], *, now: datetime | None = None,
               funcs: dict[str, TaskFn] | None = None) -> list[dict[str, Any]]:
    """Run every due task for every active user, one after another (browser work is serialised)."""
    now = now or datetime.now(UTC)
    async with session_factory() as db:
        users = (await db.execute(select(User.id, UserJobSettings).join(UserJobSettings,
                                                                        UserJobSettings.user_id == User.id)
                                  .where(User.is_active.is_(True)))).all()
        inboxes = set((await db.scalars(select(EmailIntegration.user_id).where(
            EmailIntegration.enabled.is_(True)))).all())
        states = {(st.user_id, st.task): st for st in (await db.scalars(select(SchedulerState))).all()}
    ran: list[dict[str, Any]] = []
    for user_id, s in users:
        for task in TASKS:
            due, _ = is_due(task, states.get((user_id, task)), s, user_id in inboxes, now)
            if due:
                result = await run_task(session_factory, user_id, task, now=now, funcs=funcs)
                ran.append({"user_id": str(user_id), **result})
    return ran


async def schedule_overview(db: AsyncSession, user_id: uuid.UUID, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now(UTC)
    s = await db.scalar(select(UserJobSettings).where(UserJobSettings.user_id == user_id))
    has_inbox = await db.scalar(select(EmailIntegration.id).where(EmailIntegration.user_id == user_id,
                                                                  EmailIntegration.enabled.is_(True))) is not None
    states = {st.task: st for st in (await db.scalars(select(SchedulerState).where(
        SchedulerState.user_id == user_id))).all()}
    out = []
    for task in TASKS:
        st = states.get(task)
        due, why = is_due(task, st, s, has_inbox, now) if s else (False, "no settings")
        out.append({"task": task, "due_now": due, "state": why, "last_started_at": st.last_started_at if st else None,
                    "last_finished_at": st.last_finished_at if st else None,
                    "last_status": st.last_status if st else None, "last_message": st.last_message if st else None,
                    "mode": get_settings().SCHEDULER_MODE})
    return out


# ---------------------------------------------------------------- built-in loop (desktop mode)
async def run_forever(session_factory: async_sessionmaker[AsyncSession], interval_seconds: float = 60) -> None:
    log.info("Built-in scheduler started (tick every %ss)", interval_seconds)
    while True:
        try:
            await tick(session_factory)
        except Exception:  # noqa: BLE001
            log.exception("Scheduler tick failed")
        await asyncio.sleep(interval_seconds)
