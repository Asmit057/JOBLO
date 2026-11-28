"""Answer Bank: your verified answers to application screening questions."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response, status

from app.answers import service
from app.answers.schemas import AnswerCreate, AnswerLookupOut, AnswerOut, AnswerUpdate
from app.core.audit import record_audit
from app.core.dependencies import CurrentUser, DBSession
from app.database.models import AnswerBankEntry
from app.database.models.enums import AnswerCategory, AnswerSource
from app.profiles.service import get_profile_or_404

router = APIRouter(prefix="/answers", tags=["Answer Bank"])


def _conflict() -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, "You already have an answer for this question")


@router.get("", response_model=list[AnswerOut])
async def list_answers(user: CurrentUser, db: DBSession, category: AnswerCategory | None = None,
                       verified: bool | None = None) -> Any:
    return await service.list_answers(db, user.id, category, verified)


@router.post("", response_model=AnswerOut, status_code=status.HTTP_201_CREATED)
async def create_answer(payload: AnswerCreate, user: CurrentUser, db: DBSession, request: Request) -> Any:
    normalized = service.normalize_question(payload.question)
    if await service.find_by_question(db, user.id, normalized):
        raise _conflict()
    entry = AnswerBankEntry(user_id=user.id, question=payload.question, normalized_question=normalized,
                            answer=payload.answer, category=payload.category, source=AnswerSource.MANUAL,
                            is_verified=True)
    db.add(entry)
    await db.flush()
    record_audit(db, action="answer.create", user_id=user.id, entity_type="answer_bank", entity_id=entry.id,
                 request=request)
    await db.commit()
    await db.refresh(entry)
    return entry


@router.get("/lookup", response_model=AnswerLookupOut,
            summary="Find your verified answer for a screening question (what auto-apply will use)")
async def lookup_answer(user: CurrentUser, db: DBSession,
                        question: Annotated[str, Query(min_length=3, max_length=500)]) -> AnswerLookupOut:
    match, score = await service.lookup(db, user.id, question)
    return AnswerLookupOut(question=question, match=AnswerOut.model_validate(match) if match else None,
                           score=score)


@router.post("/suggest-from-profile", response_model=list[AnswerOut], status_code=status.HTTP_201_CREATED,
             summary="Draft unverified answers from your profile values; confirm them before they are used")
async def suggest_from_profile(user: CurrentUser, db: DBSession, request: Request) -> Any:
    profile = await get_profile_or_404(db, user.id)
    created: list[AnswerBankEntry] = []
    for suggestion in service.suggestions_from_profile(profile):
        normalized = service.normalize_question(suggestion["question"])
        if await service.find_by_question(db, user.id, normalized):
            continue
        entry = AnswerBankEntry(user_id=user.id, normalized_question=normalized,
                                source=AnswerSource.PROFILE_SUGGESTION, is_verified=False, **suggestion)
        db.add(entry)
        created.append(entry)
    record_audit(db, action="answer.suggest", user_id=user.id, entity_type="answer_bank",
                 details={"created": len(created)}, request=request)
    await db.commit()
    for entry in created:
        await db.refresh(entry)
    return created


@router.patch("/{answer_id}", response_model=AnswerOut)
async def update_answer(answer_id: uuid.UUID, payload: AnswerUpdate, user: CurrentUser, db: DBSession,
                        request: Request) -> Any:
    entry = await service.get_answer(db, user.id, answer_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    changes = payload.model_dump(exclude_unset=True)
    nulls = [k for k, v in changes.items() if v is None]
    if nulls:
        raise HTTPException(422, f"These fields cannot be null: {', '.join(nulls)}")
    if "question" in changes:
        normalized = service.normalize_question(changes["question"].strip())
        other = await service.find_by_question(db, user.id, normalized)
        if other is not None and other.id != entry.id:
            raise _conflict()
        entry.question, entry.normalized_question = changes["question"].strip(), normalized
    if "answer" in changes:
        entry.answer = changes["answer"].strip()
    if "category" in changes:
        entry.category = changes["category"]
    # Editing an answer is a review of it, unless the user explicitly marks it unverified.
    entry.is_verified = changes.get("is_verified", True)
    record_audit(db, action="answer.update", user_id=user.id, entity_type="answer_bank", entity_id=entry.id,
                 details={"fields": sorted(changes)}, request=request)
    await db.commit()
    await db.refresh(entry)
    return entry


@router.delete("/{answer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_answer(answer_id: uuid.UUID, user: CurrentUser, db: DBSession, request: Request) -> Response:
    entry = await service.get_answer(db, user.id, answer_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    await db.delete(entry)
    record_audit(db, action="answer.delete", user_id=user.id, entity_type="answer_bank", entity_id=answer_id,
                 request=request)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
