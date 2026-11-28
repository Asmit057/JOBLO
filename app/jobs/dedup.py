"""Job storage and cross-platform de-duplication.

* Same source + external id -> the same row (updated in place).
* Same company + (near-)same title + compatible location across sources -> one *canonical* job;
  the others point at it via canonical_job_id. A source that supports auto-apply wins canonical status.
"""

import hashlib
import re
from datetime import UTC, datetime, timedelta

from rapidfuzz import fuzz
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_engine.skill_extractor import find_skills
from app.database.models import Job, JobMatch, JobSkill
from app.database.models.enums import ApplyChannel, JobStatus
from app.job_sources.base import NormalizedJob
from app.job_sources.utils import extract_experience

TITLE_SIMILARITY = 93  # token_sort_ratio; "Senior Backend Engineer" vs "Backend Engineer" stays distinct
DEDUP_WINDOW_DAYS = 60

_COMPANY_SUFFIXES = re.compile(
    r"\b(private limited|pvt\.? ltd\.?|pvt|ltd\.?|limited|inc\.?|llc|llp|corp\.?|corporation|co\.|gmbh|plc|"
    r"technologies|technology|solutions|software|labs|india)\b"
)
_TITLE_SYNONYMS = {r"\bsr\b": "senior", r"\bjr\b": "junior", r"\bengg?\b": "engineer", r"\bdev\b": "developer",
                   r"\bmgr\b": "manager", r"\bsde\b": "software development engineer"}


def normalize_company(name: str) -> str:
    n = name.lower().replace("&", " and ")
    n = _COMPANY_SUFFIXES.sub(" ", n)
    n = re.sub(r"[^a-z0-9 ]+", " ", n)
    return re.sub(r"\s+", " ", n).strip() or name.lower().strip()


def normalize_title(title: str) -> str:
    t = title.lower()
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)  # "(Remote)", "[Bangalore]"
    for pattern, replacement in _TITLE_SYNONYMS.items():
        t = re.sub(pattern, replacement, t)
    t = re.sub(r"[^a-z0-9+# ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_CITY_ALIASES = {"bengaluru": "bangalore", "gurugram": "gurgaon", "new delhi": "delhi", "bombay": "mumbai"}


def location_key(location: str | None, is_remote: bool) -> str:
    if is_remote and not location:
        return "remote"
    first = (location or "").split("/")[0].split(",")[0].strip().lower()
    first = _CITY_ALIASES.get(first, first)
    return "remote" if first.startswith("remote") else first


def dedup_key(company: str, title: str, loc_key: str) -> str:
    return hashlib.sha256(f"{company}|{title}|{loc_key}".encode()).hexdigest()


def _locations_compatible(a: Job, b: Job) -> bool:
    ka, kb = location_key(a.location, a.is_remote), location_key(b.location, b.is_remote)
    return not ka or not kb or ka == kb or (a.is_remote and b.is_remote)


async def upsert_job(db: AsyncSession, nj: NormalizedJob, now: datetime) -> tuple[Job, bool]:
    """Insert or update the row for (source, external_id). Returns (job, created)."""
    job = await db.scalar(select(Job).where(Job.source_key == nj.source_key, Job.external_id == nj.external_id))
    company, title = normalize_company(nj.company_name), normalize_title(nj.title)
    exp_min, exp_max = extract_experience(nj.description)
    values = nj.model_dump(exclude={"source_key", "external_id"})
    values.update(
        normalized_company=company, normalized_title=title,
        dedup_key=dedup_key(company, title, location_key(nj.location, nj.is_remote)),
        content_hash=hashlib.sha256(f"{nj.title}|{nj.description}".encode()).hexdigest(),
        experience_min=exp_min, experience_max=exp_max, last_seen_at=now, status=JobStatus.ACTIVE,
        auto_apply_supported=nj.apply_channel in (ApplyChannel.ATS_FORM, ApplyChannel.EMAIL),
    )
    created = job is None
    if created:
        job = Job(source_key=nj.source_key, external_id=nj.external_id, first_seen_at=now, **values)
        db.add(job)
        await db.flush()
    else:
        changed = job.content_hash != values["content_hash"]
        for key, value in values.items():
            setattr(job, key, value)
        if not changed:
            return job, False
    await _replace_skills(db, job)
    return job, created


async def _replace_skills(db: AsyncSession, job: Job) -> None:
    existing = {s.normalized_name: s for s in (await db.scalars(select(JobSkill).where(JobSkill.job_id == job.id)))}
    wanted = {name.lower(): name for name in find_skills(f"{job.title}\n{job.description}")}
    for norm, skill in existing.items():
        if norm not in wanted:
            await db.delete(skill)
    for norm, name in wanted.items():
        if norm not in existing:
            db.add(JobSkill(job_id=job.id, name=name, normalized_name=norm))


async def assign_canonical(db: AsyncSession, job: Job) -> Job:
    """Link the job to an existing equivalent posting (or make it canonical). Returns the canonical job."""
    if job.canonical_job_id is not None:
        canonical = await db.get(Job, job.canonical_job_id)
        if canonical is not None:
            return canonical
    if await db.scalar(select(Job.id).where(Job.canonical_job_id == job.id).limit(1)):
        return job  # already canonical for others

    since = datetime.now(UTC) - timedelta(days=DEDUP_WINDOW_DAYS)
    candidates = (await db.scalars(
        select(Job).where(
            Job.normalized_company == job.normalized_company,
            Job.id != job.id,
            Job.canonical_job_id.is_(None),
            Job.source_key != job.source_key,
            Job.last_seen_at >= since,
        )
    )).all()
    match = next((c for c in candidates if c.dedup_key == job.dedup_key), None)
    if match is None:
        match = next((c for c in candidates
                      if fuzz.token_sort_ratio(c.normalized_title, job.normalized_title) >= TITLE_SIMILARITY
                      and _locations_compatible(c, job)), None)
    if match is None:
        return job

    if job.auto_apply_supported and not match.auto_apply_supported:
        await _promote(db, new=job, old=match)
        return job
    job.canonical_job_id = match.id
    return match


async def _promote(db: AsyncSession, *, new: Job, old: Job) -> None:
    """Make `new` the canonical posting instead of `old` (e.g. an ATS posting replaces an aggregator one)."""
    await db.execute(update(Job).where(Job.canonical_job_id == old.id).values(canonical_job_id=new.id))
    old.canonical_job_id = new.id
    new.canonical_job_id = None
    # Move users' discoveries to the new canonical job, avoiding duplicate (user, job) pairs.
    already = set((await db.scalars(select(JobMatch.user_id).where(JobMatch.job_id == new.id))).all())
    for match in (await db.scalars(select(JobMatch).where(JobMatch.job_id == old.id))).all():
        if match.user_id in already:
            await db.delete(match)
        else:
            match.job_id = new.id
    await db.flush()


async def close_missing(db: AsyncSession, source_key: str, ats_board: str, seen_ids: set[str]) -> int:
    """A complete board fetch is authoritative: active jobs no longer on the board are closed."""
    rows = (await db.scalars(select(Job).where(Job.source_key == source_key, Job.ats_board == ats_board,
                                               Job.status == JobStatus.ACTIVE))).all()
    closed = 0
    for job in rows:
        if job.external_id not in seen_ids:
            job.status = JobStatus.CLOSED
            closed += 1
    return closed
