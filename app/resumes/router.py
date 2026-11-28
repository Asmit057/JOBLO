import asyncio
import hashlib
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import select

from app.ai_engine.provider import LLMProvider, get_llm_provider
from app.ai_engine.resume_analyzer import ResumeAnalyzer
from app.ai_engine.schemas import ResumeExtraction
from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.dependencies import CurrentUser, DBSession
from app.database.models import Resume
from app.database.models.enums import ParseStatus
from app.profiles.service import get_profile_or_404, verification_status
from app.resumes import service
from app.resumes.importer import import_extraction
from app.resumes.parser import TextExtractionError, extract_text
from app.resumes.schemas import ResumeImportOut, ResumeOut, ResumeParseOut, ResumeUpdate
from app.resumes.storage import StorageBackend, get_storage

router = APIRouter(prefix="/resumes", tags=["Resumes"])
Storage = Annotated[StorageBackend, Depends(get_storage)]
MIN_TEXT_CHARS = 50


@router.post("", response_model=ResumeOut, status_code=status.HTTP_201_CREATED,
             summary="Upload an original resume (PDF/DOCX), stored exactly as uploaded")
async def upload_resume(
    user: CurrentUser,
    db: DBSession,
    storage: Storage,
    request: Request,
    file: Annotated[UploadFile, File(description="PDF or DOCX resume")],
    label: Annotated[str | None, Form(max_length=100)] = None,
    make_primary: Annotated[bool, Form()] = False,
) -> Any:
    validated = await service.read_and_validate(file)
    duplicate = await service.find_duplicate(db, user.id, validated.sha256)
    if duplicate is not None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"message": "This exact file is already uploaded", "resume_id": str(duplicate.id)})

    first_resume = not await service.has_any(db, user.id)
    key = service.new_storage_key(user.id, validated.extension)
    await storage.save(key, validated.content)

    resume = Resume(
        user_id=user.id,
        label=label,
        original_filename=validated.filename,
        content_type=validated.content_type,
        file_size=len(validated.content),
        sha256=validated.sha256,
        storage_key=key,
        is_primary=False,
    )
    db.add(resume)
    try:
        await db.flush()
        if make_primary or first_resume:
            await service.set_primary(db, user.id, resume)
        record_audit(db, action="resume.upload", user_id=user.id, entity_type="resume", entity_id=resume.id,
                     details={"sha256": validated.sha256, "size": len(validated.content)}, request=request)
        await db.commit()
    except Exception:
        await db.rollback()
        await storage.delete(key)
        raise
    await db.refresh(resume)
    return resume


@router.get("", response_model=list[ResumeOut])
async def list_resumes(user: CurrentUser, db: DBSession) -> Any:
    return await service.list_resumes(db, user.id)


@router.get("/{resume_id}", response_model=ResumeOut)
async def get_resume(resume_id: uuid.UUID, user: CurrentUser, db: DBSession) -> Any:
    return await service.get_resume_or_404(db, user.id, resume_id)


@router.get("/{resume_id}/download", summary="Download the original file, byte-for-byte")
async def download_resume(resume_id: uuid.UUID, user: CurrentUser, db: DBSession, storage: Storage) -> Response:
    resume = await service.get_resume_or_404(db, user.id, resume_id)
    content = await storage.load(resume.storage_key)
    if hashlib.sha256(content).hexdigest() != resume.sha256:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Stored resume failed integrity check")
    disposition = f"attachment; filename*=UTF-8''{quote(resume.original_filename)}"
    return Response(
        content=content,
        media_type=resume.content_type,
        headers={"Content-Disposition": disposition, "X-Content-SHA256": resume.sha256},
    )


@router.patch("/{resume_id}", response_model=ResumeOut)
async def update_resume(resume_id: uuid.UUID, payload: ResumeUpdate, user: CurrentUser, db: DBSession,
                        request: Request) -> Any:
    resume = await service.get_resume_or_404(db, user.id, resume_id)
    changes = payload.model_dump(exclude_unset=True)
    if "label" in changes:
        resume.label = changes["label"]
    if changes.get("is_primary") is True:
        await service.set_primary(db, user.id, resume)
    elif changes.get("is_primary") is False and resume.is_primary:
        raise HTTPException(422,
                            "Choose another resume as primary instead of unsetting this one")
    record_audit(db, action="resume.update", user_id=user.id, entity_type="resume", entity_id=resume.id,
                 details={"fields": sorted(changes)}, request=request)
    await db.commit()
    await db.refresh(resume)
    return resume


@router.put("/{resume_id}/file", response_model=ResumeOut,
            summary="Replace the file of an existing resume (keeps its id, label and primary flag)")
async def replace_resume_file(
    resume_id: uuid.UUID,
    user: CurrentUser,
    db: DBSession,
    storage: Storage,
    request: Request,
    file: Annotated[UploadFile, File(description="PDF or DOCX resume")],
) -> Any:
    resume = await service.get_resume_or_404(db, user.id, resume_id)
    validated = await service.read_and_validate(file)
    duplicate = await service.find_duplicate(db, user.id, validated.sha256)
    if duplicate is not None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"message": "This exact file is already uploaded", "resume_id": str(duplicate.id)})

    old_key, new_key = resume.storage_key, service.new_storage_key(user.id, validated.extension)
    await storage.save(new_key, validated.content)
    resume.storage_key = new_key
    resume.original_filename = validated.filename
    resume.content_type = validated.content_type
    resume.file_size = len(validated.content)
    resume.sha256 = validated.sha256
    resume.parse_status, resume.parse_method, resume.parsed_at = ParseStatus.NOT_PARSED, None, None
    resume.parse_error, resume.extracted_text, resume.extracted_data = None, None, None
    record_audit(db, action="resume.replace", user_id=user.id, entity_type="resume", entity_id=resume.id,
                 details={"sha256": validated.sha256}, request=request)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        await storage.delete(new_key)
        raise
    await storage.delete(old_key)
    await db.refresh(resume)
    return resume


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_resume(resume_id: uuid.UUID, user: CurrentUser, db: DBSession, storage: Storage,
                        request: Request) -> Response:
    resume = await service.get_resume_or_404(db, user.id, resume_id)
    was_primary, key = resume.is_primary, resume.storage_key
    await db.delete(resume)
    await db.flush()
    if was_primary:
        successor = await db.scalar(
            select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc()).limit(1)
        )
        if successor is not None:
            successor.is_primary = True
    record_audit(db, action="resume.delete", user_id=user.id, entity_type="resume", entity_id=resume_id,
                 request=request)
    await db.commit()
    await storage.delete(key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- Phase 2: parsing & import
@router.post("/{resume_id}/parse", response_model=ResumeParseOut,
             summary="Extract profile suggestions from a resume (the file itself is never changed)")
async def parse_resume(
    resume_id: uuid.UUID,
    user: CurrentUser,
    db: DBSession,
    storage: Storage,
    request: Request,
    llm: Annotated[LLMProvider | None, Depends(get_llm_provider)],
    use_ai: bool = True,
) -> ResumeParseOut:
    resume = await service.get_resume_or_404(db, user.id, resume_id)
    content = await storage.load(resume.storage_key)
    resume.parsed_at = datetime.now(UTC)
    resume.extracted_data = None
    resume.parse_error = None
    text = ""
    try:
        text = await asyncio.to_thread(extract_text, content, resume.content_type)
    except TextExtractionError as exc:
        resume.parse_status, resume.parse_error, resume.parse_method = ParseStatus.FAILED, str(exc)[:500], None
    else:
        resume.extracted_text = text
        if len(text) < MIN_TEXT_CHARS:
            resume.parse_status, resume.parse_method = ParseStatus.NO_TEXT, None
            resume.parse_error = ("No selectable text found (is it a scanned image?). "
                                  "OCR is not supported yet; please add your details manually.")
        else:
            analyzer = ResumeAnalyzer(llm, max_chars=get_settings().AI_MAX_RESUME_CHARS)
            extraction = await analyzer.analyze(text, use_ai=use_ai)
            resume.parse_status, resume.parse_method = ParseStatus.PARSED, extraction.method
            resume.extracted_data = extraction.model_dump(mode="json")

    record_audit(db, action="resume.parse", user_id=user.id, entity_type="resume", entity_id=resume.id,
                 details={"status": resume.parse_status, "method": resume.parse_method}, request=request)
    await db.commit()
    return _parse_out(resume, len(text))


@router.get("/{resume_id}/parse", response_model=ResumeParseOut, summary="Get the last parse result")
async def get_parse_result(resume_id: uuid.UUID, user: CurrentUser, db: DBSession) -> ResumeParseOut:
    resume = await service.get_resume_or_404(db, user.id, resume_id)
    return _parse_out(resume, len(resume.extracted_text or ""))


@router.post("/{resume_id}/import", response_model=ResumeImportOut,
             summary="Add parsed suggestions to your profile as UNVERIFIED items for review")
async def import_resume(resume_id: uuid.UUID, user: CurrentUser, db: DBSession, request: Request) -> ResumeImportOut:
    resume = await service.get_resume_or_404(db, user.id, resume_id)
    if resume.parse_status != ParseStatus.PARSED or not resume.extracted_data:
        raise HTTPException(status.HTTP_409_CONFLICT, "Parse this resume successfully before importing it")
    extraction = ResumeExtraction.model_validate(resume.extracted_data)
    profile = await get_profile_or_404(db, user.id)
    summary = import_extraction(db, profile, resume.id, extraction)
    record_audit(db, action="resume.import", user_id=user.id, entity_type="resume", entity_id=resume.id,
                 details={"created": summary.created, "fields": summary.profile_fields_filled}, request=request)
    await db.commit()
    await db.refresh(profile, ["skills", "education", "experience", "certifications", "projects"])
    return ResumeImportOut(resume_id=resume.id, summary=summary,
                           verification=await verification_status(db, profile))


def _parse_out(resume: Resume, text_chars: int) -> ResumeParseOut:
    return ResumeParseOut(
        resume_id=resume.id,
        parse_status=resume.parse_status,
        parse_method=resume.parse_method,
        parsed_at=resume.parsed_at,
        parse_error=resume.parse_error,
        text_characters=text_chars,
        extraction=ResumeExtraction.model_validate(resume.extracted_data) if resume.extracted_data else None,
    )
