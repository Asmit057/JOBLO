from httpx import AsyncClient
from sqlalchemy import text

from tests.conftest import API, register_and_login


async def test_answer_crud_and_encryption(client: AsyncClient, auth_headers: dict[str, str], session_factory) -> None:  # noqa: ANN001
    r = await client.post(f"{API}/answers", headers=auth_headers, json={
        "question": "Are you authorised to work in India?", "answer": "Yes", "category": "WORK_AUTHORIZATION"})
    assert r.status_code == 201, r.text
    answer = r.json()
    assert answer["source"] == "MANUAL" and answer["is_verified"] is True

    dup = await client.post(f"{API}/answers", headers=auth_headers,
                            json={"question": "are you AUTHORISED to work in india", "answer": "No"})
    assert dup.status_code == 409

    r = await client.patch(f"{API}/answers/{answer['id']}", headers=auth_headers, json={"answer": "Yes, citizen"})
    assert r.json()["answer"] == "Yes, citizen"

    await client.post(f"{API}/answers", headers=auth_headers, json={
        "question": "What is your expected CTC?", "answer": "24,00,000 INR secret-marker", "category": "SALARY"})
    async with session_factory() as s:
        raw = [row[0] for row in (await s.execute(text("SELECT answer FROM answer_bank"))).all()]
    assert all("secret-marker" not in v and "citizen" not in v for v in raw)

    assert len((await client.get(f"{API}/answers?category=SALARY", headers=auth_headers)).json()) == 1
    assert (await client.delete(f"{API}/answers/{answer['id']}", headers=auth_headers)).status_code == 204
    assert len((await client.get(f"{API}/answers", headers=auth_headers)).json()) == 1


async def test_lookup_uses_only_verified_answers(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    created = (await client.post(f"{API}/answers", headers=auth_headers, json={
        "question": "What is your notice period?", "answer": "30 days", "category": "NOTICE_PERIOD"})).json()

    r = (await client.get(f"{API}/answers/lookup", headers=auth_headers,
                          params={"question": "Notice period?"})).json()
    assert r["match"]["answer"] == "30 days" and r["score"] >= 88

    r = (await client.get(f"{API}/answers/lookup", headers=auth_headers,
                          params={"question": "Do you require visa sponsorship?"})).json()
    assert r["match"] is None  # unknown question -> automation must ask the user

    await client.patch(f"{API}/answers/{created['id']}", headers=auth_headers, json={"is_verified": False})
    r = (await client.get(f"{API}/answers/lookup", headers=auth_headers,
                          params={"question": "What is your notice period?"})).json()
    assert r["match"] is None


async def test_suggest_from_profile_is_unverified_and_idempotent(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    await client.patch(f"{API}/profile", headers=auth_headers, json={
        "notice_period_days": 30, "total_experience_years": 4.5, "current_salary": 1500000,
        "expected_salary_min": 1800000, "expected_salary_max": 2400000, "current_location": "Pune"})
    r = await client.post(f"{API}/answers/suggest-from-profile", headers=auth_headers)
    assert r.status_code == 201
    answers = {a["question"]: a for a in r.json()}
    assert answers["What is your notice period?"]["answer"] == "30 days"
    assert answers["What is your expected annual CTC?"]["answer"] == "1,800,000 INR - 2,400,000 INR"
    assert all(a["is_verified"] is False and a["source"] == "PROFILE_SUGGESTION" for a in answers.values())

    # Not used by automation until confirmed.
    lookup = (await client.get(f"{API}/answers/lookup", headers=auth_headers,
                               params={"question": "What is your notice period?"})).json()
    assert lookup["match"] is None
    notice = answers["What is your notice period?"]
    await client.patch(f"{API}/answers/{notice['id']}", headers=auth_headers, json={"is_verified": True})
    lookup = (await client.get(f"{API}/answers/lookup", headers=auth_headers,
                               params={"question": "What is your notice period?"})).json()
    assert lookup["match"]["answer"] == "30 days"

    assert (await client.post(f"{API}/answers/suggest-from-profile", headers=auth_headers)).json() == []


async def test_answers_are_isolated_per_user(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    a = (await client.post(f"{API}/answers", headers=auth_headers,
                           json={"question": "Willing to relocate?", "answer": "Yes"})).json()
    bob = await register_and_login(client, email="bob@example.com", full_name="Bob")
    assert (await client.get(f"{API}/answers", headers=bob)).json() == []
    assert (await client.patch(f"{API}/answers/{a['id']}", headers=bob, json={"answer": "No"})).status_code == 404
    lookup = (await client.get(f"{API}/answers/lookup", headers=bob,
                               params={"question": "Willing to relocate?"})).json()
    assert lookup["match"] is None
