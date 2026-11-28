import re
import uuid
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AnswerBankEntry, CandidateProfile
from app.database.models.enums import AnswerCategory

# A stored question must be at least this similar to be reused automatically.
MATCH_THRESHOLD = 88.0


def normalize_question(question: str) -> str:
    q = question.lower()
    q = re.sub(r"[^\w\s]", " ", q)
    return re.sub(r"\s+", " ", q).strip()[:500]


async def list_answers(db: AsyncSession, user_id: uuid.UUID, category: AnswerCategory | None = None,
                       verified: bool | None = None) -> list[AnswerBankEntry]:
    stmt = select(AnswerBankEntry).where(AnswerBankEntry.user_id == user_id)
    if category is not None:
        stmt = stmt.where(AnswerBankEntry.category == category)
    if verified is not None:
        stmt = stmt.where(AnswerBankEntry.is_verified.is_(verified))
    return list((await db.scalars(stmt.order_by(AnswerBankEntry.created_at))).all())


async def get_answer(db: AsyncSession, user_id: uuid.UUID, answer_id: uuid.UUID) -> AnswerBankEntry | None:
    return await db.scalar(
        select(AnswerBankEntry).where(AnswerBankEntry.id == answer_id, AnswerBankEntry.user_id == user_id)
    )


async def find_by_question(db: AsyncSession, user_id: uuid.UUID, normalized: str) -> AnswerBankEntry | None:
    return await db.scalar(select(AnswerBankEntry).where(
        AnswerBankEntry.user_id == user_id, AnswerBankEntry.normalized_question == normalized))


async def lookup(db: AsyncSession, user_id: uuid.UUID, question: str) -> tuple[AnswerBankEntry | None, float]:
    """Best *verified* answer for a question. Semantic (embedding) matching is added in Phase 4."""
    target = normalize_question(question)
    best: AnswerBankEntry | None = None
    best_score = 0.0
    for entry in await list_answers(db, user_id, verified=True):
        score = float(fuzz.token_set_ratio(target, entry.normalized_question))
        if score > best_score:
            best, best_score = entry, score
    if best_score < MATCH_THRESHOLD:
        return None, round(best_score, 1)
    return best, round(best_score, 1)


def _money(amount: int, currency: str) -> str:
    return f"{amount:,} {currency}"


def suggestions_from_profile(profile: CandidateProfile) -> list[dict[str, Any]]:
    """Draft answers to common screening questions using the profile's own values (never invented)."""
    out: list[dict[str, Any]] = []
    cur = profile.salary_currency
    if profile.notice_period_days is not None:
        days = profile.notice_period_days
        out.append({"question": "What is your notice period?", "category": AnswerCategory.NOTICE_PERIOD,
                    "answer": "Immediately available" if days == 0 else f"{days} days"})
    if profile.total_experience_years is not None:
        out.append({"question": "How many years of total work experience do you have?",
                    "category": AnswerCategory.EXPERIENCE, "answer": f"{profile.total_experience_years:g}"})
    if profile.current_salary is not None:
        out.append({"question": "What is your current annual CTC?", "category": AnswerCategory.SALARY,
                    "answer": _money(profile.current_salary, cur)})
    lo, hi = profile.expected_salary_min, profile.expected_salary_max
    if lo is not None or hi is not None:
        expected = (_money(lo, cur) + " - " + _money(hi, cur)) if lo is not None and hi is not None \
            else _money(lo if lo is not None else hi, cur)  # type: ignore[arg-type]
        out.append({"question": "What is your expected annual CTC?", "category": AnswerCategory.SALARY,
                    "answer": expected})
    if profile.current_location:
        out.append({"question": "What is your current location?", "category": AnswerCategory.LOCATION,
                    "answer": profile.current_location})
    if profile.phone:
        out.append({"question": "What is your phone number?", "category": AnswerCategory.CONTACT,
                    "answer": profile.phone})
    if profile.linkedin_url:
        out.append({"question": "What is your LinkedIn profile URL?", "category": AnswerCategory.CONTACT,
                    "answer": profile.linkedin_url})
    return out
