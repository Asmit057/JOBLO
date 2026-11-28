"""Per-user daily application counters. The user's timezone decides when "today" starts.

Even with the daily limit switched off, a hard ceiling (HARD_DAILY_APPLICATION_CAP) applies for responsible use.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.models import DailyApplicationCounter, UserJobSettings
from app.jobs.dedup import normalize_company


@dataclass
class Usage:
    day: date
    timezone: str
    submitted_today: int
    automatic_today: int
    approved_today: int
    daily_limit: int | None        # None = user disabled their limit (hard cap still applies)
    hard_cap: int
    remaining: int
    per_company_limit: int | None
    per_company_today: dict[str, int]

    def company_remaining(self, company: str) -> int | None:
        if self.per_company_limit is None:
            return None
        return max(0, self.per_company_limit - self.per_company_today.get(normalize_company(company), 0))


def local_today(timezone: str, now: datetime | None = None) -> date:
    now = now or datetime.now(UTC)
    return now.astimezone(ZoneInfo(timezone)).date()


async def _counter(db: AsyncSession, user_id: uuid.UUID, day: date, *,
                   lock: bool = False) -> DailyApplicationCounter | None:
    stmt = select(DailyApplicationCounter).where(DailyApplicationCounter.user_id == user_id,
                                                 DailyApplicationCounter.day == day)
    if lock:
        stmt = stmt.with_for_update()  # serialises concurrent submissions on PostgreSQL
    return await db.scalar(stmt)


async def get_usage(db: AsyncSession, settings_row: UserJobSettings, now: datetime | None = None) -> Usage:
    day = local_today(settings_row.timezone, now)
    counter = await _counter(db, settings_row.user_id, day)
    total = counter.total if counter else 0
    hard_cap = get_settings().HARD_DAILY_APPLICATION_CAP
    limit = settings_row.daily_application_limit if settings_row.daily_limit_enabled else None
    effective = min(limit, hard_cap) if limit is not None else hard_cap
    return Usage(
        day=day, timezone=settings_row.timezone, submitted_today=total,
        automatic_today=counter.automatic if counter else 0, approved_today=counter.approved if counter else 0,
        daily_limit=limit, hard_cap=hard_cap, remaining=max(0, effective - total),
        per_company_limit=settings_row.per_company_daily_limit,
        per_company_today=dict(counter.per_company) if counter else {},
    )


async def record_submission(db: AsyncSession, settings_row: UserJobSettings, company: str, *, automatic: bool,
                            now: datetime | None = None) -> Usage:
    """Count one submitted application (called by the auto-apply engine after a confirmed submission)."""
    day = local_today(settings_row.timezone, now)
    counter = await _counter(db, settings_row.user_id, day, lock=True)
    if counter is None:
        counter = DailyApplicationCounter(user_id=settings_row.user_id, day=day, total=0, automatic=0, approved=0,
                                          per_company={})
        db.add(counter)
    counter.total += 1
    if automatic:
        counter.automatic += 1
    else:
        counter.approved += 1
    key = normalize_company(company)
    per_company = dict(counter.per_company or {})
    per_company[key] = per_company.get(key, 0) + 1
    counter.per_company = per_company
    await db.flush()
    return await get_usage(db, settings_row, now)
