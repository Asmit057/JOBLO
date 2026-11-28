import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import AnyUrl, BaseModel
from sqlalchemy.exc import IntegrityError

from app.core.audit import record_audit
from app.core.dependencies import CurrentUser, DBSession
from app.database.models.enums import DataSource
from app.database.repositories.profiles import PROFILE_ITEM_MODELS, ProfileItemRepository
from app.profiles import service
from app.profiles.schemas import (
    CertificationCreate,
    CertificationOut,
    CertificationUpdate,
    EducationCreate,
    EducationOut,
    EducationUpdate,
    ExperienceCreate,
    ExperienceOut,
    ExperienceUpdate,
    PendingField,
    PendingReview,
    ProfileOut,
    ProfileUpdate,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    ReviewRequest,
    SkillCreate,
    SkillOut,
    SkillUpdate,
    VerificationStatus,
)

router = APIRouter(prefix="/profile", tags=["Candidate Profile"])

_DATE_PAIRS = (("start_date", "end_date"), ("issue_date", "expiry_date"))


def _to_db(data: dict[str, Any]) -> dict[str, Any]:
    """Convert pydantic-only types (URLs) into plain values for the ORM."""
    return {k: (str(v) if isinstance(v, AnyUrl) else v) for k, v in data.items()}


@router.get("", response_model=ProfileOut)
async def get_profile(user: CurrentUser, db: DBSession) -> Any:
    return await service.get_profile_or_404(db, user.id)


@router.patch("", response_model=ProfileOut)
async def update_profile(payload: ProfileUpdate, user: CurrentUser, db: DBSession, request: Request) -> Any:
    profile = await service.get_profile_or_404(db, user.id)
    changes = _to_db(payload.model_dump(exclude_unset=True))
    if "full_name" in changes and changes["full_name"] is None:
        raise HTTPException(422, "full_name cannot be empty")
    for key, value in changes.items():
        setattr(profile, key, value)
    # Editing a resume-filled field means the user has reviewed it.
    if profile.unverified_fields:
        profile.unverified_fields = [f for f in profile.unverified_fields if f not in changes]
    if profile.is_verified and not (await service.verification_status(db, profile)).can_verify:
        service.invalidate_verification(profile)
    record_audit(db, action="profile.update", user_id=user.id, entity_type="candidate_profile",
                 entity_id=profile.id, details={"fields": sorted(changes)}, request=request)
    await db.commit()
    await db.refresh(profile)
    return profile


@router.get("/verification", response_model=VerificationStatus)
async def get_verification(user: CurrentUser, db: DBSession) -> VerificationStatus:
    profile = await service.get_profile_or_404(db, user.id)
    return await service.verification_status(db, profile)


@router.post("/verify", response_model=VerificationStatus)
async def verify(user: CurrentUser, db: DBSession, request: Request) -> VerificationStatus:
    profile = await service.get_profile_or_404(db, user.id)
    state = await service.verify_profile(db, profile)
    record_audit(db, action="profile.verify", user_id=user.id, entity_type="candidate_profile",
                 entity_id=profile.id, request=request)
    await db.commit()
    return state


@router.get("/pending-review", response_model=PendingReview,
            summary="Everything imported from a resume that you still need to review")
async def pending_review(user: CurrentUser, db: DBSession) -> PendingReview:
    profile = await service.get_profile_or_404(db, user.id)
    return PendingReview(
        profile_fields=[PendingField(field=f, value=getattr(profile, f, None)) for f in profile.unverified_fields],
        **{section: [item for item in getattr(profile, section) if not item.is_verified]
           for section in PROFILE_ITEM_MODELS},
    )


@router.post("/review", response_model=VerificationStatus,
             summary="Bulk verify or reject resume suggestions and confirm/clear resume-filled fields")
async def review(payload: ReviewRequest, user: CurrentUser, db: DBSession, request: Request) -> VerificationStatus:
    profile = await service.get_profile_or_404(db, user.id)
    not_found: list[str] = []
    for decision in payload.items:
        repo = ProfileItemRepository(db, PROFILE_ITEM_MODELS[decision.section])
        item = await repo.get(profile.id, decision.id)
        if item is None:
            not_found.append(str(decision.id))
            continue
        if decision.action == "verify":
            item.is_verified = True
        else:
            await repo.delete(item)
    if not_found:
        await db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"message": "Items not found", "ids": not_found})

    pending = set(profile.unverified_fields or [])
    unknown = (set(payload.confirm_fields) | set(payload.reject_fields)) - pending
    if unknown:
        await db.rollback()
        raise HTTPException(422, {"message": "These fields are not pending review", "fields": sorted(unknown)})
    for field in payload.reject_fields:
        setattr(profile, field, None)
    profile.unverified_fields = [f for f in profile.unverified_fields
                                 if f not in payload.confirm_fields and f not in payload.reject_fields]

    record_audit(db, action="profile.review", user_id=user.id, entity_type="candidate_profile", entity_id=profile.id,
                 details={"items": len(payload.items), "confirmed_fields": payload.confirm_fields,
                          "rejected_fields": payload.reject_fields}, request=request)
    await db.commit()
    await db.refresh(profile, ["skills", "education", "experience", "certifications", "projects"])
    return await service.verification_status(db, profile)


def _prepare(section: str, data: dict[str, Any]) -> dict[str, Any]:
    if section == "skills" and data.get("name"):
        data["normalized_name"] = data["name"].strip().lower()
    if section == "experience" and data.get("is_current"):
        data["end_date"] = None
    return data


def _check_item_dates(item: Any) -> None:
    for start_attr, end_attr in _DATE_PAIRS:
        start, end = getattr(item, start_attr, None), getattr(item, end_attr, None)
        if start and end and end < start:
            raise HTTPException(422, "End date cannot be before start date")


def _register_item_routes(
    section: str,
    create_schema: type[BaseModel],
    update_schema: type[BaseModel],
    out_schema: type[BaseModel],
) -> None:
    model = PROFILE_ITEM_MODELS[section]
    entity = model.__tablename__

    async def list_items(user: CurrentUser, db: DBSession) -> Any:
        profile = await service.get_profile_or_404(db, user.id)
        return await ProfileItemRepository(db, model).list(profile.id)

    async def create_item(payload: create_schema, user: CurrentUser, db: DBSession, request: Request) -> Any:  # type: ignore[valid-type]
        profile = await service.get_profile_or_404(db, user.id)
        data = _prepare(section, _to_db(payload.model_dump()))
        item = ProfileItemRepository(db, model).add(
            profile.id, {**data, "source": DataSource.MANUAL, "is_verified": True}
        )
        await _commit_item(db, user.id, "create", entity, item, request)
        return item

    async def update_item(
        item_id: uuid.UUID, payload: update_schema, user: CurrentUser, db: DBSession, request: Request  # type: ignore[valid-type]
    ) -> Any:
        profile = await service.get_profile_or_404(db, user.id)
        repo = ProfileItemRepository(db, model)
        item = await repo.get(profile.id, item_id)
        if item is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{section} item not found")
        data = _prepare(section, _to_db(payload.model_dump(exclude_unset=True)))
        if data.get("is_verified") is None:
            data["is_verified"] = True  # the user reviewed it by editing it
        repo.apply(item, data)
        _check_item_dates(item)
        if not item.is_verified:
            service.invalidate_verification(profile)
        await _commit_item(db, user.id, "update", entity, item, request)
        return item

    async def delete_item(item_id: uuid.UUID, user: CurrentUser, db: DBSession, request: Request) -> Response:
        profile = await service.get_profile_or_404(db, user.id)
        repo = ProfileItemRepository(db, model)
        item = await repo.get(profile.id, item_id)
        if item is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{section} item not found")
        await repo.delete(item)
        record_audit(db, action=f"{entity}.delete", user_id=user.id, entity_type=entity, entity_id=item_id,
                     request=request)
        await db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    path = f"/{section}"
    router.add_api_route(path, list_items, methods=["GET"], response_model=list[out_schema],
                         name=f"list_{section}", summary=f"List {section}")
    router.add_api_route(path, create_item, methods=["POST"], response_model=out_schema,
                         status_code=status.HTTP_201_CREATED, name=f"create_{section}", summary=f"Add {section}")
    router.add_api_route(f"{path}/{{item_id}}", update_item, methods=["PATCH"], response_model=out_schema,
                         name=f"update_{section}", summary=f"Update {section} item")
    router.add_api_route(f"{path}/{{item_id}}", delete_item, methods=["DELETE"],
                         status_code=status.HTTP_204_NO_CONTENT, name=f"delete_{section}",
                         summary=f"Delete {section} item")


async def _commit_item(db: DBSession, user_id: uuid.UUID, verb: str, entity: str, item: Any,
                       request: Request) -> None:
    try:
        await db.flush()
        record_audit(db, action=f"{entity}.{verb}", user_id=user_id, entity_type=entity, entity_id=item.id,
                     request=request)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This item already exists in your profile") from None
    await db.refresh(item)


_register_item_routes("skills", SkillCreate, SkillUpdate, SkillOut)
_register_item_routes("education", EducationCreate, EducationUpdate, EducationOut)
_register_item_routes("experience", ExperienceCreate, ExperienceUpdate, ExperienceOut)
_register_item_routes("certifications", CertificationCreate, CertificationUpdate, CertificationOut)
_register_item_routes("projects", ProjectCreate, ProjectUpdate, ProjectOut)
