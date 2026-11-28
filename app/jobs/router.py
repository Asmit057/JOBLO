import asyncio
import uuid
from datetime import date, datetime, time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_engine.embeddings import EmbeddingProvider, get_embedding_provider
from app.ai_engine.job_matcher import COMPONENT_LABELS
from app.ai_engine.provider import LLMProvider, get_llm_provider
from app.automation import service as automation_service
from app.core.audit import record_audit
from app.core.dependencies import CurrentUser, DBSession
from app.database.models import DiscoveryRun, Job, JobMatch, JobSkill, UserJobSettings
from app.database.models.enums import ApplyChannel, JobStatus, MatchStatus
from app.database.session import get_session_factory
from app.job_sources.registry import CONNECTOR_CLASSES
from app.jobs import discovery
from app.jobs.matching import refresh_eligibility, score_user_matches
from app.jobs.schemas import (
    DiscoveryRunOut,
    JobDetail,
    JobPage,
    JobSourceLink,
    JobStats,
    JobSummary,
    MatchAnalysis,
    MatchComponentOut,
    MatchStatusUpdate,
    RescoreResult,
)

router = APIRouter(prefix="/jobs", tags=["Job Discovery & Matching"])
SessionFactory = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]
LLM = Annotated[LLMProvider | None, Depends(get_llm_provider)]
Embedder = Annotated[EmbeddingProvider | None, Depends(get_embedding_provider)]
_background: set[Any] = set()


@router.post("/discover", response_model=DiscoveryRunOut, status_code=status.HTTP_202_ACCEPTED,
             summary="Search all enabled sources now, then score the jobs (each source runs independently)")
async def discover(
    user: CurrentUser,
    db: DBSession,
    session_factory: SessionFactory,
    request: Request,
    llm: LLM,
    embedder: Embedder,
    wait: bool = Query(False, description="Wait for the run to finish and return its results"),
    sources: str | None = Query(None, description="Comma-separated source keys to run (default: all enabled)"),
) -> Any:
    only = [s.strip() for s in sources.split(",") if s.strip()] if sources else None
    if only:
        unknown = set(only) - set(CONNECTOR_CLASSES)
        if unknown:
            raise HTTPException(422, f"Unknown sources: {', '.join(sorted(unknown))}")
    run = await discovery.start_run(db, user.id)
    if run is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A discovery run is already in progress")
    record_audit(db, action="jobs.discover", user_id=user.id, entity_type="discovery_run", entity_id=run.id,
                 details={"sources": only or "all"}, request=request)
    await db.commit()

    work = discovery.execute_run(session_factory, run.id, only_sources=only, llm=llm, embedder=embedder)
    if wait:
        await work
        await db.refresh(run)
        return run
    # Fire-and-forget within the API process (Celery takes this over in the automation phase).
    task = asyncio.create_task(work)
    _background.add(task)
    task.add_done_callback(_background.discard)
    return run


@router.get("/runs", response_model=list[DiscoveryRunOut])
async def list_runs(user: CurrentUser, db: DBSession, limit: int = Query(20, ge=1, le=100)) -> Any:
    stmt = select(DiscoveryRun).where(DiscoveryRun.user_id == user.id).order_by(DiscoveryRun.started_at.desc())
    return (await db.scalars(stmt.limit(limit))).all()


@router.get("/runs/{run_id}", response_model=DiscoveryRunOut)
async def get_run(run_id: uuid.UUID, user: CurrentUser, db: DBSession) -> Any:
    run = await db.scalar(select(DiscoveryRun).where(DiscoveryRun.id == run_id, DiscoveryRun.user_id == user.id))
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    return run


@router.post("/rescore", response_model=RescoreResult,
             summary="Re-score your jobs now (only changed ones unless force=true)")
async def rescore_all(user: CurrentUser, db: DBSession, request: Request, llm: LLM, embedder: Embedder,
                      force: bool = False) -> RescoreResult:
    stats = await score_user_matches(db, user.id, llm=llm, embedder=embedder, force=force)
    record_audit(db, action="jobs.rescore", user_id=user.id, details={"scored": stats["scored"], "force": force},
                 request=request)
    await db.commit()
    return RescoreResult(**stats)


async def _user_settings(db: AsyncSession, user_id: uuid.UUID) -> UserJobSettings:
    row = await db.scalar(select(UserJobSettings).where(UserJobSettings.user_id == user_id))
    assert row is not None
    return row


@router.get("/stats", response_model=JobStats, summary="Dashboard numbers for discovered and matched jobs")
async def job_stats(user: CurrentUser, db: DBSession) -> JobStats:
    s = await _user_settings(db, user.id)
    active = (JobMatch.user_id == user.id) & (Job.status == JobStatus.ACTIVE)
    not_dismissed = JobMatch.status != MatchStatus.DISMISSED
    eligible = JobMatch.status == MatchStatus.MATCHED

    def count(cond: Any) -> Any:
        return func.sum(case((cond, 1), else_=0))

    row = (await db.execute(
        select(
            count(not_dismissed),
            count(not_dismissed & JobMatch.match_score.is_not(None)),
            count(not_dismissed & JobMatch.location_fit.notin_(("MISMATCH", "PREFERENCE_MISMATCH"))
                  & JobMatch.match_score.is_not(None)),
            count(not_dismissed & (JobMatch.match_score >= s.minimum_match_score)),
            count(eligible),
            count(eligible & Job.auto_apply_supported.is_(True)),
            count(not_dismissed & Job.auto_apply_supported.is_(False)),
            count(JobMatch.status == MatchStatus.DISMISSED),
            func.avg(case((not_dismissed, JobMatch.match_score), else_=None)),
        ).select_from(JobMatch).join(Job, Job.id == JobMatch.job_id).where(active)
    )).one()
    total, scored, prefs_ok, above, elig, elig_auto, assisted, dismissed = (int(v or 0) for v in row[:8])
    avg = row[8]
    return JobStats(
        total_discovered=total, scored=scored, unscored=total - scored, matching_preferences=prefs_ok,
        above_threshold=above, eligible_matches=elig, eligible_auto_apply=elig_auto, user_assisted=assisted,
        dismissed=dismissed, average_score=round(float(avg), 1) if avg is not None else None,
        filtering_enabled=s.job_filtering_enabled, minimum_match_score=s.minimum_match_score,
    )


# ---------------------------------------------------------------- listing & detail
def _analysis(job: Job, match: JobMatch, s: UserJobSettings) -> MatchAnalysis | None:
    b = match.breakdown
    if not b:
        return None
    weights = dict(s.match_weights)
    contributions = b.get("contributions", {})
    components = {
        k: MatchComponentOut(label=c.get("label", COMPONENT_LABELS.get(k, k)), score=c.get("score"),
                             summary=c.get("summary", ""), weight=weights.get(k, 0),
                             points=contributions.get(k), details=c.get("details", {}))
        for k, c in b.get("components", {}).items()
    }
    meets = None if match.match_score is None else match.match_score >= s.minimum_match_score
    return MatchAnalysis(
        score=match.match_score, confidence=match.confidence, explanation=match.explanation, components=components,
        matched_skills=match.matched_skills, missing_skills=match.missing_skills,
        missing_preferred_skills=b.get("missing_preferred_skills", []), experience_fit=match.experience_fit,
        location_fit=match.location_fit, education_fit=match.education_fit, highlights=b.get("highlights", []),
        gaps=b.get("gaps", []), requirements=b.get("requirements", {}), scored_at=match.scored_at,
        filtering_enabled=s.job_filtering_enabled, minimum_match_score=s.minimum_match_score, meets_threshold=meets,
        eligible_for_auto_apply=match.status == MatchStatus.MATCHED and job.auto_apply_supported,
    )


async def _decorate(db: AsyncSession, rows: list[tuple[Job, JobMatch]], detail: bool = False,
                    s: UserJobSettings | None = None) -> list[dict[str, Any]]:
    ids = [job.id for job, _ in rows]
    skills: dict[uuid.UUID, list[str]] = {i: [] for i in ids}
    also: dict[uuid.UUID, list[JobSourceLink]] = {i: [] for i in ids}
    if ids:
        for sk in (await db.scalars(select(JobSkill).where(JobSkill.job_id.in_(ids)).order_by(JobSkill.name))).all():
            skills[sk.job_id].append(sk.name)
        for d in (await db.scalars(select(Job).where(Job.canonical_job_id.in_(ids)))).all():
            also[d.canonical_job_id].append(JobSourceLink(  # type: ignore[index]
                source_key=d.source_key, original_url=d.original_url, apply_channel=d.apply_channel))
    out = []
    model = JobDetail if detail else JobSummary
    for job, match in rows:
        data = {c: getattr(job, c) for c in model.model_fields if hasattr(job, c) and c != "match"}
        data.update(skills=skills[job.id], also_on=also[job.id], match_status=match.status,
                    discovered_at=match.discovered_at, match_score=match.match_score, confidence=match.confidence,
                    matched_skills=match.matched_skills, missing_skills=match.missing_skills,
                    experience_fit=match.experience_fit, location_fit=match.location_fit)
        if detail and s is not None:
            data["match"] = _analysis(job, match, s)
        out.append(data)
    return out


@router.get("", response_model=JobPage, summary="Your discovered jobs with match scores (one entry per job)")
async def list_jobs(
    user: CurrentUser,
    db: DBSession,
    q: str | None = Query(None, max_length=200, description="Search in title and company"),
    company: str | None = Query(None, max_length=200),
    location: str | None = Query(None, max_length=200),
    source: str | None = Query(None, max_length=50),
    remote: bool | None = None,
    auto_apply: bool | None = Query(None, description="true = auto-apply capable, false = user-assisted"),
    apply_channel: ApplyChannel | None = None,
    match_status: MatchStatus | None = None,
    min_score: int | None = Query(None, ge=0, le=100),
    eligible: bool | None = Query(None, description="true = MATCHED (would enter the auto-apply queue)"),
    posted_after: date | None = None,
    include_closed: bool = False,
    sort: Literal["score", "posted", "discovered"] = "score",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JobPage:
    stmt = select(Job, JobMatch).join(JobMatch, JobMatch.job_id == Job.id).where(JobMatch.user_id == user.id)
    if match_status is not None:
        stmt = stmt.where(JobMatch.status == match_status)
    else:
        stmt = stmt.where(JobMatch.status != MatchStatus.DISMISSED)
    if eligible is not None:
        stmt = stmt.where((JobMatch.status == MatchStatus.MATCHED) if eligible
                          else (JobMatch.status != MatchStatus.MATCHED))
    if min_score is not None:
        stmt = stmt.where(JobMatch.match_score >= min_score)
    if not include_closed:
        stmt = stmt.where(Job.status == JobStatus.ACTIVE)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Job.title).like(like), func.lower(Job.company_name).like(like)))
    if company:
        stmt = stmt.where(func.lower(Job.company_name).like(f"%{company.lower()}%"))
    if location:
        stmt = stmt.where(func.lower(Job.location).like(f"%{location.lower()}%"))
    if source:
        stmt = stmt.where(Job.source_key == source)
    if remote is not None:
        stmt = stmt.where(Job.is_remote.is_(remote))
    if auto_apply is not None:
        stmt = stmt.where(Job.auto_apply_supported.is_(auto_apply))
    if apply_channel is not None:
        stmt = stmt.where(Job.apply_channel == apply_channel)
    if posted_after is not None:
        stmt = stmt.where(Job.posted_at >= datetime.combine(posted_after, time.min))

    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = {
        "score": (JobMatch.match_score.desc().nulls_last(), Job.posted_at.desc().nulls_last()),
        "posted": (Job.posted_at.desc().nulls_last(), JobMatch.discovered_at.desc()),
        "discovered": (JobMatch.discovered_at.desc(),),
    }[sort]
    stmt = stmt.order_by(*order, Job.id).limit(limit).offset(offset)
    rows = [(job, match) for job, match in (await db.execute(stmt)).all()]
    return JobPage(total=total, items=[JobSummary(**d) for d in await _decorate(db, rows)])


async def _get_user_job(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> tuple[Job, JobMatch]:
    row = (await db.execute(select(Job, JobMatch).join(JobMatch, JobMatch.job_id == Job.id)
                            .where(Job.id == job_id, JobMatch.user_id == user_id))).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return row[0], row[1]


async def _detail(db: AsyncSession, user_id: uuid.UUID, job: Job, match: JobMatch) -> JobDetail:
    s = await _user_settings(db, user_id)
    data = (await _decorate(db, [(job, match)], detail=True, s=s))[0]
    ctx = await automation_service.load_context(db, user_id)
    data["automation"] = automation_service.decision_for(ctx, job, match).as_dict()
    return JobDetail(**data)


@router.get("/{job_id}", response_model=JobDetail, summary="Job detail with the full, explained match analysis")
async def get_job(job_id: uuid.UUID, user: CurrentUser, db: DBSession) -> JobDetail:
    job, match = await _get_user_job(db, user.id, job_id)
    return await _detail(db, user.id, job, match)


@router.post("/{job_id}/rescore", response_model=JobDetail, summary="Re-analyse and re-score one job now")
async def rescore_job(job_id: uuid.UUID, user: CurrentUser, db: DBSession, llm: LLM, embedder: Embedder) -> JobDetail:
    job, match = await _get_user_job(db, user.id, job_id)
    if match.status not in (MatchStatus.DISCOVERED, MatchStatus.MATCHED, MatchStatus.PENDING_APPROVAL,
                            MatchStatus.READY_TO_APPLY) or job.status != JobStatus.ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only active, not-yet-applied jobs can be re-scored")
    await score_user_matches(db, user.id, llm=llm, embedder=embedder, job_ids=[job.id], force=True)
    await db.commit()
    return await _detail(db, user.id, job, match)


@router.patch("/{job_id}/status", response_model=JobDetail, summary="Dismiss a job or restore it")
async def update_job_status(job_id: uuid.UUID, payload: MatchStatusUpdate, user: CurrentUser, db: DBSession,
                            request: Request) -> JobDetail:
    if payload.status not in (MatchStatus.DISMISSED, MatchStatus.DISCOVERED):
        raise HTTPException(422, "Only DISMISSED or DISCOVERED can be set here; other statuses come from automation")
    job, match = await _get_user_job(db, user.id, job_id)
    match.status = payload.status
    if payload.status == MatchStatus.DISCOVERED:  # restored: re-apply the filtering rules
        await db.flush()
        await refresh_eligibility(db, user.id, await _user_settings(db, user.id))
    record_audit(db, action="jobs.status", user_id=user.id, entity_type="job_match", entity_id=match.id,
                 details={"status": payload.status}, request=request)
    await db.commit()
    return await _detail(db, user.id, job, match)
