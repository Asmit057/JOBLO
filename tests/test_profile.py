from httpx import AsyncClient
from sqlalchemy import select, text

from app.database.models import CandidateProfile, CandidateSkill
from app.database.models.enums import DataSource
from tests.conftest import API

COMPLETE_PROFILE = {
    "contact_email": "asha.rao@example.com",
    "phone": "+91 98765 43210",
    "current_location": "Bengaluru",
    "total_experience_years": 4.5,
    "current_designation": "Backend Engineer",
    "expected_salary_min": 1800000,
    "expected_salary_max": 2400000,
    "notice_period_days": 30,
    "linkedin_url": "https://www.linkedin.com/in/asha-example",
}


async def test_profile_created_at_registration(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = await client.get(f"{API}/profile", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["full_name"] == "Asha Rao"
    assert body["is_verified"] is False
    assert body["salary_currency"] == "INR"
    assert body["skills"] == []


async def test_update_profile_and_phone_is_encrypted_at_rest(
    client: AsyncClient, auth_headers: dict[str, str], session_factory
) -> None:  # noqa: ANN001
    r = await client.patch(f"{API}/profile", headers=auth_headers, json=COMPLETE_PROFILE)
    assert r.status_code == 200, r.text
    assert r.json()["phone"] == "+91 98765 43210"
    assert r.json()["linkedin_url"].startswith("https://www.linkedin.com/")

    async with session_factory() as s:
        raw = (await s.execute(text("SELECT phone FROM candidate_profiles"))).scalar_one()
    assert "98765" not in raw


async def test_invalid_salary_range_rejected(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = await client.patch(f"{API}/profile", headers=auth_headers,
                           json={"expected_salary_min": 200, "expected_salary_max": 100})
    assert r.status_code == 422


async def test_skill_crud_and_duplicates(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = await client.post(f"{API}/profile/skills", headers=auth_headers,
                          json={"name": "Python", "years_experience": 4, "proficiency": "ADVANCED"})
    assert r.status_code == 201, r.text
    skill = r.json()
    assert skill["source"] == "MANUAL" and skill["is_verified"] is True

    dup = await client.post(f"{API}/profile/skills", headers=auth_headers, json={"name": " python "})
    assert dup.status_code == 409

    r = await client.patch(f"{API}/profile/skills/{skill['id']}", headers=auth_headers,
                           json={"years_experience": 5})
    assert r.status_code == 200 and r.json()["years_experience"] == 5

    assert len((await client.get(f"{API}/profile/skills", headers=auth_headers)).json()) == 1
    assert (await client.delete(f"{API}/profile/skills/{skill['id']}", headers=auth_headers)).status_code == 204
    assert (await client.get(f"{API}/profile/skills", headers=auth_headers)).json() == []


async def test_experience_and_education_validation(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    bad = await client.post(f"{API}/profile/education", headers=auth_headers,
                            json={"institution": "IIT", "degree": "B.Tech", "start_date": "2020-01-01",
                                  "end_date": "2019-01-01"})
    assert bad.status_code == 422

    r = await client.post(f"{API}/profile/experience", headers=auth_headers,
                          json={"company": "Acme", "title": "SDE", "start_date": "2021-06-01",
                                "end_date": "2022-01-01", "is_current": True,
                                "technologies": ["FastAPI", "fastapi", "PostgreSQL"]})
    assert r.status_code == 201, r.text
    assert r.json()["end_date"] is None  # current role has no end date
    assert r.json()["technologies"] == ["FastAPI", "PostgreSQL"]

    # A partial update that would make the range invalid is rejected too.
    edu = (await client.post(f"{API}/profile/education", headers=auth_headers,
                             json={"institution": "IIT", "degree": "B.Tech", "start_date": "2016-07-01",
                                   "end_date": "2020-05-01"})).json()
    r = await client.patch(f"{API}/profile/education/{edu['id']}", headers=auth_headers,
                           json={"end_date": "2015-01-01"})
    assert r.status_code == 422


async def test_certifications_and_projects(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = await client.post(f"{API}/profile/certifications", headers=auth_headers,
                          json={"name": "AWS SAA", "issuer": "AWS", "credential_url": "https://aws.example/c/1"})
    assert r.status_code == 201, r.text
    r = await client.post(f"{API}/profile/projects", headers=auth_headers,
                          json={"name": "Job bot", "technologies": ["Python"], "url": "https://github.com/x/y"})
    assert r.status_code == 201, r.text
    profile = (await client.get(f"{API}/profile", headers=auth_headers)).json()
    assert len(profile["certifications"]) == 1 and len(profile["projects"]) == 1


async def test_verification_requires_required_fields_and_reviewed_items(
    client: AsyncClient, auth_headers: dict[str, str], session_factory
) -> None:  # noqa: ANN001
    status = (await client.get(f"{API}/profile/verification", headers=auth_headers)).json()
    assert status["can_verify"] is False
    assert "phone" in status["missing_required_fields"]
    assert (await client.post(f"{API}/profile/verify", headers=auth_headers)).status_code == 409

    await client.patch(f"{API}/profile", headers=auth_headers, json=COMPLETE_PROFILE)
    await client.post(f"{API}/profile/skills", headers=auth_headers, json={"name": "Python"})

    # Simulate a fact extracted from a resume (Phase 2): it starts unverified.
    async with session_factory() as s:
        profile = await s.scalar(select(CandidateProfile))
        s.add(CandidateSkill(profile_id=profile.id, name="Kafka", normalized_name="kafka",
                             source=DataSource.RESUME, is_verified=False))
        await s.commit()

    r = await client.post(f"{API}/profile/verify", headers=auth_headers)
    assert r.status_code == 409
    assert r.json()["detail"]["unverified_counts"]["skills"] == 1

    skills = (await client.get(f"{API}/profile/skills", headers=auth_headers)).json()
    kafka = next(s for s in skills if s["name"] == "Kafka")
    assert kafka["source"] == "RESUME" and kafka["is_verified"] is False
    r = await client.patch(f"{API}/profile/skills/{kafka['id']}", headers=auth_headers, json={"is_verified": True})
    assert r.json()["is_verified"] is True

    r = await client.post(f"{API}/profile/verify", headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["is_verified"] is True

    # Flagging an item as unverified again drops the profile's verified state.
    await client.patch(f"{API}/profile/skills/{kafka['id']}", headers=auth_headers, json={"is_verified": False})
    assert (await client.get(f"{API}/profile", headers=auth_headers)).json()["is_verified"] is False
