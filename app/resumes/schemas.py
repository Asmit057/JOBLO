import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.ai_engine.schemas import ResumeExtraction
from app.database.models.enums import ParseStatus
from app.profiles.schemas import VerificationStatus
from app.resumes.importer import ImportSummary


class ResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str | None
    original_filename: str
    content_type: str
    file_size: int
    sha256: str = Field(description="Checksum of the original file; downloads always match it")
    is_primary: bool = Field(description="Used unchanged for every application in SAME_RESUME mode")
    parse_status: ParseStatus
    parse_method: str | None
    parsed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ResumeParseOut(BaseModel):
    resume_id: uuid.UUID
    parse_status: ParseStatus
    parse_method: str | None
    parsed_at: datetime | None
    parse_error: str | None
    text_characters: int
    extraction: ResumeExtraction | None = Field(
        description="Suggestions only. Import them to your profile, then review and verify each item."
    )


class ResumeImportOut(BaseModel):
    resume_id: uuid.UUID
    summary: ImportSummary
    verification: VerificationStatus


class ResumeUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=100)
    is_primary: bool | None = None
