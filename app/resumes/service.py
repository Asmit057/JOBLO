"""Original resume handling. Files are never modified: what you upload is what gets sent."""

import hashlib
import io
import re
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.models import Resume

PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_EXTENSIONS = {".pdf": PDF_TYPE, ".docx": DOCX_TYPE}


@dataclass(frozen=True)
class ValidatedFile:
    content: bytes
    filename: str
    content_type: str
    extension: str
    sha256: str


def sanitize_filename(name: str | None) -> str:
    name = (name or "resume").replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip() or "resume"
    return name[-255:]


def _is_docx(content: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = set(zf.namelist())
    except zipfile.BadZipFile:
        return False
    return "word/document.xml" in names and "[Content_Types].xml" in names


async def read_and_validate(upload: UploadFile) -> ValidatedFile:
    max_bytes = get_settings().max_resume_size_bytes
    content = await upload.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(413,
                            f"Resume must be at most {get_settings().MAX_RESUME_SIZE_MB} MB")
    if not content:
        raise HTTPException(422, "Uploaded file is empty")

    filename = sanitize_filename(upload.filename)
    extension = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if extension not in _EXTENSIONS:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only PDF and DOCX resumes are supported")

    # Check the real file content, not just the name.
    valid = content.startswith(b"%PDF-") if extension == ".pdf" else _is_docx(content)
    if not valid:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            f"File content is not a valid {extension[1:].upper()} document")

    return ValidatedFile(
        content=content,
        filename=filename,
        content_type=_EXTENSIONS[extension],
        extension=extension,
        sha256=hashlib.sha256(content).hexdigest(),
    )


def new_storage_key(user_id: uuid.UUID, extension: str) -> str:
    return f"{user_id}/resumes/{uuid.uuid4().hex}{extension}"


async def list_resumes(db: AsyncSession, user_id: uuid.UUID) -> list[Resume]:
    stmt = select(Resume).where(Resume.user_id == user_id).order_by(Resume.created_at.desc())
    return list((await db.scalars(stmt)).all())


async def get_resume_or_404(db: AsyncSession, user_id: uuid.UUID, resume_id: uuid.UUID) -> Resume:
    resume = await db.scalar(select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id))
    if resume is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resume not found")
    return resume


async def find_duplicate(db: AsyncSession, user_id: uuid.UUID, sha256: str) -> Resume | None:
    return await db.scalar(select(Resume).where(Resume.user_id == user_id, Resume.sha256 == sha256))


async def set_primary(db: AsyncSession, user_id: uuid.UUID, resume: Resume) -> None:
    await db.execute(
        update(Resume).where(Resume.user_id == user_id, Resume.id != resume.id).values(is_primary=False)
    )
    resume.is_primary = True


async def has_any(db: AsyncSession, user_id: uuid.UUID) -> bool:
    return await db.scalar(select(Resume.id).where(Resume.user_id == user_id).limit(1)) is not None
