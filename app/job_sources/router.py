"""Source integration management: sources on/off, tracked companies, read-only email integration."""

import asyncio
import uuid
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.dependencies import CurrentUser, DBSession
from app.database.models import EmailIntegration, TrackedCompany
from app.job_sources.base import ConnectorError, EmailAccess, HttpFetcher, SearchCriteria
from app.job_sources.company_careers import check_robots, detect_ats_links, extract_job_postings
from app.job_sources.email_alerts import verify_imap_login
from app.job_sources.registry import CONNECTOR_CLASSES, build_connector
from app.job_sources.schemas import (
    CompanyCreate,
    CompanyOut,
    CompanyUpdate,
    DetectedBoard,
    DetectRequest,
    DetectResult,
    EmailIntegrationIn,
    EmailIntegrationOut,
    SourceOut,
    SourceUpdate,
)
from app.job_sources.seed_companies import seed_companies
from app.job_sources.utils import detect_ats
from app.jobs.discovery import build_criteria, ensure_sources, user_source_configs

router = APIRouter(tags=["Source Integrations"])


# ---------------------------------------------------------------- sources
@router.get("/sources", response_model=list[SourceOut])
async def list_sources(user: CurrentUser, db: DBSession) -> list[SourceOut]:
    settings = get_settings()
    sources = await ensure_sources(db)
    configs = await user_source_configs(db, user.id)
    criteria: SearchCriteria = await build_criteria(db, user.id, settings)
    await db.commit()
    out = []
    async with httpx.AsyncClient() as client:  # never used for requests here; connectors need a fetcher
        fetcher = HttpFetcher(client)
        for key, cls in CONNECTOR_CLASSES.items():
            configured, hint = build_connector(key, fetcher, settings).is_configured(criteria)
            s, c = sources[key], configs[key]
            out.append(SourceOut(
                key=key, name=cls.display_name, kind=cls.kind, description=cls.description,
                auto_apply_supported=cls.auto_apply_supported, enabled=c.enabled,
                auto_apply_enabled=c.auto_apply_enabled and cls.auto_apply_supported, configured=configured,
                configuration_hint=hint, health=s.status, last_success_at=s.last_success_at,
                last_error=s.last_error, your_last_run_at=c.last_run_at, your_last_status=c.last_status,
                your_last_job_count=c.last_job_count,
            ))
    return out


@router.patch("/sources/{key}", response_model=SourceOut)
async def update_source(key: str, payload: SourceUpdate, user: CurrentUser, db: DBSession,
                        request: Request) -> SourceOut:
    if key not in CONNECTOR_CLASSES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown source")
    configs = await user_source_configs(db, user.id)
    changes = payload.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(configs[key], field, value)
    record_audit(db, action="sources.update", user_id=user.id, entity_type="source", entity_id=key,
                 details=changes, request=request)
    await db.commit()
    return next(s for s in await list_sources(user, db) if s.key == key)


# ---------------------------------------------------------------- tracked companies
async def _get_company(db: AsyncSession, user_id: uuid.UUID, company_id: uuid.UUID) -> TrackedCompany:
    company = await db.scalar(select(TrackedCompany).where(TrackedCompany.id == company_id,
                                                           TrackedCompany.user_id == user_id))
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Company not found")
    return company


@router.get("/companies", response_model=list[CompanyOut], tags=["Tracked Companies"])
async def list_companies(user: CurrentUser, db: DBSession) -> Any:
    stmt = select(TrackedCompany).where(TrackedCompany.user_id == user.id).order_by(TrackedCompany.name)
    return (await db.scalars(stmt)).all()


@router.post("/companies", response_model=CompanyOut, status_code=status.HTTP_201_CREATED, tags=["Tracked Companies"])
async def add_company(payload: CompanyCreate, user: CurrentUser, db: DBSession, request: Request) -> Any:
    if payload.careers_url is not None:
        ats, token = detect_ats(str(payload.careers_url))
        if ats and payload.ats_type == "careers_page":
            raise HTTPException(422, {"message": f"This URL is a {ats} board; add it with ats_type={ats}",
                                      "ats_type": ats, "board_token": token})
    company = TrackedCompany(user_id=user.id, name=payload.name, ats_type=payload.ats_type.value,
                             board_token=payload.board_token,
                             careers_url=str(payload.careers_url) if payload.careers_url else None)
    db.add(company)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You already track this board") from None
    record_audit(db, action="companies.create", user_id=user.id, entity_type="tracked_company",
                 entity_id=company.id, request=request)
    await db.commit()
    await db.refresh(company)
    return company


@router.post("/companies/seed", response_model=list[CompanyOut], tags=["Tracked Companies"],
             summary="Add the starter list of India/remote-friendly companies (idempotent)")
async def seed(user: CurrentUser, db: DBSession, request: Request) -> Any:
    added = await seed_companies(db, user.id)
    record_audit(db, action="companies.seed", user_id=user.id, details={"added": added}, request=request)
    await db.commit()
    return await list_companies(user, db)


@router.post("/companies/detect", response_model=DetectResult, tags=["Tracked Companies"],
             summary="Find which public ATS board a company's careers page uses")
async def detect_board(payload: DetectRequest, user: CurrentUser) -> DetectResult:
    url = str(payload.careers_url)
    ats, token = detect_ats(url)
    if ats and token:
        return DetectResult(careers_url=url, boards=[DetectedBoard(ats_type=ats, board_token=token)],
                            job_postings_on_page=0, message=f"This is a {ats} board.")
    settings = get_settings()
    async with httpx.AsyncClient(timeout=settings.CONNECTOR_TIMEOUT_SECONDS, follow_redirects=True,
                                 headers={"User-Agent": settings.CONNECTOR_USER_AGENT}) as client:
        fetcher = HttpFetcher(client, max_retries=1, backoff=settings.CONNECTOR_BACKOFF_SECONDS)
        try:
            await check_robots(fetcher, url, settings.CONNECTOR_USER_AGENT, {})
            page = await fetcher.get_text(url) or ""
        except ConnectorError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    boards = [DetectedBoard(ats_type=a, board_token=t) for a, t in detect_ats_links(page)]
    postings = len(extract_job_postings(page))
    if boards:
        message = "Found a supported ATS board: add it as a company with that ats_type and board_token."
    elif postings:
        message = "No ATS board found, but the page has structured job data: add it with ats_type=careers_page."
    else:
        message = "No supported board or structured job data found on this page."
    return DetectResult(careers_url=url, boards=boards, job_postings_on_page=postings, message=message)


@router.patch("/companies/{company_id}", response_model=CompanyOut, tags=["Tracked Companies"])
async def update_company(company_id: uuid.UUID, payload: CompanyUpdate, user: CurrentUser, db: DBSession,
                         request: Request) -> Any:
    company = await _get_company(db, user.id, company_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        if value is None:
            raise HTTPException(422, f"{key} cannot be null")
        setattr(company, key, value)
    record_audit(db, action="companies.update", user_id=user.id, entity_type="tracked_company",
                 entity_id=company.id, request=request)
    await db.commit()
    await db.refresh(company)
    return company


@router.delete("/companies/{company_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Tracked Companies"])
async def delete_company(company_id: uuid.UUID, user: CurrentUser, db: DBSession, request: Request) -> Response:
    company = await _get_company(db, user.id, company_id)
    await db.delete(company)
    record_audit(db, action="companies.delete", user_id=user.id, entity_type="tracked_company",
                 entity_id=company_id, request=request)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- email integration (read-only IMAP)
async def _get_integration(db: AsyncSession, user_id: uuid.UUID) -> EmailIntegration | None:
    return await db.scalar(select(EmailIntegration).where(EmailIntegration.user_id == user_id))


@router.get("/integrations/email", response_model=EmailIntegrationOut, tags=["Email Integration"])
async def get_email_integration(user: CurrentUser, db: DBSession) -> Any:
    integration = await _get_integration(db, user.id)
    if integration is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Email is not connected")
    return integration


@router.put("/integrations/email", response_model=EmailIntegrationOut, tags=["Email Integration"],
            summary="Connect your inbox read-only so job-alert emails (LinkedIn, Naukri, ...) can be read")
async def put_email_integration(payload: EmailIntegrationIn, user: CurrentUser, db: DBSession,
                                request: Request) -> Any:
    integration = await _get_integration(db, user.id)
    if integration is None:
        integration = EmailIntegration(user_id=user.id, **payload.model_dump())
        db.add(integration)
    else:
        for key, value in payload.model_dump().items():
            setattr(integration, key, value)
        integration.last_error = None
    record_audit(db, action="email_integration.update", user_id=user.id, entity_type="email_integration",
                 details={"host": payload.imap_host}, request=request)
    await db.commit()
    await db.refresh(integration)
    return integration


@router.post("/integrations/email/test", tags=["Email Integration"], summary="Check the read-only IMAP login")
async def test_email_integration(user: CurrentUser, db: DBSession) -> dict[str, Any]:
    integration = await _get_integration(db, user.id)
    if integration is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Email is not connected")
    access = EmailAccess(host=integration.imap_host, port=integration.imap_port, username=integration.username,
                         password=integration.password, folder=integration.folder)
    try:
        await asyncio.to_thread(verify_imap_login, access)
    except ConnectorError as exc:
        integration.last_error = str(exc)[:500]
        await db.commit()
        return {"ok": False, "error": str(exc)}
    integration.last_error = None
    await db.commit()
    return {"ok": True}


@router.delete("/integrations/email", status_code=status.HTTP_204_NO_CONTENT, tags=["Email Integration"])
async def delete_email_integration(user: CurrentUser, db: DBSession, request: Request) -> Response:
    integration = await _get_integration(db, user.id)
    if integration is not None:
        await db.delete(integration)
        record_audit(db, action="email_integration.delete", user_id=user.id, request=request)
        await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
