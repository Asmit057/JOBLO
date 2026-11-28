import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import CandidateProfile
from app.database.repositories.profiles import count_unverified, get_profile_for_user
from app.profiles.schemas import VerificationStatus

# Facts automation cannot work without; verification is blocked until they exist.
REQUIRED_PROFILE_FIELDS = ("full_name", "contact_email", "phone", "current_location", "total_experience_years")


async def get_profile_or_404(db: AsyncSession, user_id: uuid.UUID) -> CandidateProfile:
    profile = await get_profile_for_user(db, user_id)
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found")
    return profile


def invalidate_verification(profile: CandidateProfile) -> None:
    profile.is_verified = False
    profile.verified_at = None


async def verification_status(db: AsyncSession, profile: CandidateProfile) -> VerificationStatus:
    unverified = await count_unverified(db, profile.id)
    unverified["profile_fields"] = len(profile.unverified_fields or [])
    missing = [f for f in REQUIRED_PROFILE_FIELDS if getattr(profile, f) in (None, "")]
    has_skills = len(profile.skills) > 0
    if not has_skills:
        missing.append("skills (at least one)")
    return VerificationStatus(
        is_verified=profile.is_verified,
        verified_at=profile.verified_at,
        unverified_counts=unverified,
        missing_required_fields=missing,
        can_verify=not missing and sum(unverified.values()) == 0,
    )


async def verify_profile(db: AsyncSession, profile: CandidateProfile) -> VerificationStatus:
    state = await verification_status(db, profile)
    if not state.can_verify:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "message": "Review all unverified items and fill required fields before verifying",
                "unverified_counts": state.unverified_counts,
                "missing_required_fields": state.missing_required_fields,
            },
        )
    profile.is_verified = True
    profile.verified_at = datetime.now(UTC)
    return await verification_status(db, profile)
