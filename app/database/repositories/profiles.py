"""Data access for profiles and profile items. Every query is scoped to one user's profile."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    CandidateProfile,
    CandidateSkill,
    Certification,
    Education,
    Experience,
    Project,
)

PROFILE_ITEM_MODELS: dict[str, type] = {
    "skills": CandidateSkill,
    "education": Education,
    "experience": Experience,
    "certifications": Certification,
    "projects": Project,
}


async def get_profile_for_user(db: AsyncSession, user_id: uuid.UUID) -> CandidateProfile | None:
    return await db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))


class ProfileItemRepository[T]:
    def __init__(self, db: AsyncSession, model: type[T]) -> None:
        self.db = db
        self.model = model

    async def list(self, profile_id: uuid.UUID) -> list[T]:
        stmt = (
            select(self.model)
            .where(self.model.profile_id == profile_id)  # type: ignore[attr-defined]
            .order_by(self.model.created_at)  # type: ignore[attr-defined]
        )
        return list((await self.db.scalars(stmt)).all())

    async def get(self, profile_id: uuid.UUID, item_id: uuid.UUID) -> T | None:
        stmt = select(self.model).where(
            self.model.id == item_id,  # type: ignore[attr-defined]
            self.model.profile_id == profile_id,  # type: ignore[attr-defined]
        )
        return await self.db.scalar(stmt)

    def add(self, profile_id: uuid.UUID, data: dict[str, Any]) -> T:
        item = self.model(profile_id=profile_id, **data)
        self.db.add(item)
        return item

    @staticmethod
    def apply(item: T, data: dict[str, Any]) -> T:
        for key, value in data.items():
            setattr(item, key, value)
        return item

    async def delete(self, item: T) -> None:
        await self.db.delete(item)


async def count_unverified(db: AsyncSession, profile_id: uuid.UUID) -> dict[str, int]:
    counts: dict[str, int] = {}
    for section, model in PROFILE_ITEM_MODELS.items():
        stmt = select(func.count()).select_from(model).where(
            model.profile_id == profile_id, model.is_verified.is_(False)  # type: ignore[attr-defined]
        )
        counts[section] = int(await db.scalar(stmt) or 0)
    return counts
