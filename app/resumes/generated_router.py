"""Tailored resumes: create for a job, list, preview (HTML) and download (PDF)."""

import hashlib
import uuid
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.core.dependencies import CurrentUser, DBSession
from app.database.models import Job, JobMatch
from app.database.models.generated_resume import GeneratedResume
from app.resumes import generated
from app.resumes.storage import StorageBackend, get_storage
from app.resumes.tailor import TailoredResume, render_html

router = APIRouter(tags=["Tailored Resumes"])
Storage = Annotated[StorageBackend, Depends(get_storage)]


class GeneratedResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    application_id: uuid.UUID | None
    version: int
    filename: str
    file_size: int
    sha256: str
    changes: list[str]
    created_at: datetime


async def _get(db: DBSession, user_id: uuid.UUID, gen_id: uuid.UUID) -> GeneratedResume:
    row = await db.scalar(select(GeneratedResume).where(GeneratedResume.id == gen_id,
                                                        GeneratedResume.user_id == user_id))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tailored resume not found")
    return row


@router.post("/jobs/{job_id}/tailored-resume", response_model=GeneratedResumeOut, status_code=status.HTTP_201_CREATED,
             summary="Build a resume for this job from your verified profile (re-ordered, never invented)")
async def create(job_id: uuid.UUID, user: CurrentUser, db: DBSession, storage: Storage, force: bool = False) -> Any:
    job = (await db.execute(select(Job).join(JobMatch, JobMatch.job_id == Job.id)
                            .where(Job.id == job_id, JobMatch.user_id == user.id))).scalar_one_or_none()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    try:
        row = await generated.generate_for_job(db, storage, user.id, job, force=force)
    except generated.NotEnoughToTailorError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    await db.commit()
    return row


@router.get("/resumes/generated", response_model=list[GeneratedResumeOut])
async def list_generated(user: CurrentUser, db: DBSession, job_id: uuid.UUID | None = None) -> Any:
    stmt = select(GeneratedResume).where(GeneratedResume.user_id == user.id)
    if job_id:
        stmt = stmt.where(GeneratedResume.job_id == job_id)
    return (await db.scalars(stmt.order_by(GeneratedResume.created_at.desc()))).all()


@router.get("/resumes/generated/{gen_id}/preview", response_class=HTMLResponse)
async def preview(gen_id: uuid.UUID, user: CurrentUser, db: DBSession) -> HTMLResponse:
    row = await _get(db, user.id, gen_id)
    return HTMLResponse(render_html(TailoredResume(**row.content)))


@router.get("/resumes/generated/{gen_id}/download")
async def download(gen_id: uuid.UUID, user: CurrentUser, db: DBSession, storage: Storage) -> Response:
    row = await _get(db, user.id, gen_id)
    data = await storage.load(row.storage_key)
    if hashlib.sha256(data).hexdigest() != row.sha256:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Integrity check failed")
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(row.filename)}"})
