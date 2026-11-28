"""Phase 6: tailored resumes are re-ordered selections of VERIFIED facts, never new content."""

import asyncio

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.database.models import CandidateProfile, CandidateSkill, Job
from app.database.models.enums import DataSource
from app.resumes import generated
from app.resumes.tailor import TailoredResume, UngroundedContentError, assert_grounded, render_html, tailor
from tests.conftest import API, register_and_login
from tests.test_automation import ready_user
from tests.test_form_engine import browser


async def add_experience(client: AsyncClient, headers: dict[str, str]) -> None:
    await client.post(f"{API}/profile/experience", headers=headers, json={
        "company": "Acme Corp", "title": "Backend Engineer", "start_date": "2021-06-01", "is_current": True,
        "achievements": ["Organised the team offsite", "Built FastAPI services on PostgreSQL serving 2M requests/day"],
        "technologies": ["Docker", "FastAPI", "PostgreSQL"]})
    await client.post(f"{API}/profile/projects", headers=headers, json={
        "name": "Recipe app", "description": "A hobby cooking site", "technologies": ["React"]})
    await client.post(f"{API}/profile/projects", headers=headers, json={
        "name": "Payments API", "description": "Python FastAPI service", "technologies": ["Python", "FastAPI"]})


async def test_tailored_resume_reorders_verified_facts_only(client: AsyncClient, auth_headers: dict[str, str],
                                                             session_factory) -> None:  # noqa: ANN001
    await ready_user(client, auth_headers)
    await add_experience(client, auth_headers)
    async with session_factory() as s:
        job = await s.scalar(select(Job).where(Job.title == "Senior Backend Engineer"))
        profile = await s.scalar(select(CandidateProfile))
        s.add(CandidateSkill(profile_id=profile.id, name="Kafka", normalized_name="kafka", source=DataSource.RESUME,
                             is_verified=False))
        await s.commit()

    r = await client.post(f"{API}/jobs/{job.id}/tailored-resume", headers=auth_headers)
    assert r.status_code == 201, r.text
    gen = r.json()
    assert gen["filename"] == "Asha Rao - GitLab.pdf" and gen["version"] == 1
    assert any("Skills relevant to this job listed first" in c for c in gen["changes"])

    html = (await client.get(f"{API}/resumes/generated/{gen['id']}/preview", headers=auth_headers)).text
    assert "Kafka" not in html  # an unverified skill never appears
    assert html.index("Built FastAPI services") < html.index("Organised the team offsite")  # relevant first
    assert html.index("Payments API") < html.index("Recipe app")
    pdf = await client.get(f"{API}/resumes/generated/{gen['id']}/download", headers=auth_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    # Same profile + job -> reused; a profile change -> a new version.
    again = (await client.post(f"{API}/jobs/{job.id}/tailored-resume", headers=auth_headers)).json()
    assert again["id"] == gen["id"]
    await client.post(f"{API}/profile/skills", headers=auth_headers, json={"name": "Terraform"})
    v2 = (await client.post(f"{API}/jobs/{job.id}/tailored-resume", headers=auth_headers)).json()
    assert v2["version"] == 2

    bob = await register_and_login(client, email="bob@example.com", full_name="Bob")
    assert (await client.get(f"{API}/resumes/generated/{gen['id']}/preview", headers=bob)).status_code == 404
    assert (await client.post(f"{API}/jobs/{job.id}/tailored-resume", headers=bob)).status_code == 404


async def test_grounding_guard(session_factory, client: AsyncClient, auth_headers: dict[str, str]) -> None:  # noqa: ANN001
    await client.post(f"{API}/profile/skills", headers=auth_headers, json={"name": "Python"})
    async with session_factory() as s:
        profile = await s.scalar(select(CandidateProfile))
        resume = tailor(profile, job_title="Backend Engineer", job_description="Python", required=["Python"],
                        preferred=[])
        resume.skills.append("Quantum Computing")  # anything not in the profile must be caught
        with pytest.raises(UngroundedContentError):
            assert_grounded(resume, profile)


async def test_not_enough_verified_data(client: AsyncClient, auth_headers: dict[str, str], session_factory) -> None:  # noqa: ANN001
    async with session_factory() as s:
        s.add(Job(source_key="x", external_id="1", title="Dev", normalized_title="dev", company_name="X",
                  normalized_company="x", original_url="https://x", dedup_key="k", content_hash="h"))
        await s.commit()
        job = await s.scalar(select(Job))
        profile = await s.scalar(select(CandidateProfile))
        with pytest.raises(generated.NotEnoughToTailorError):
            await generated.generate_for_job(s, None, profile.user_id, job)  # type: ignore[arg-type]


@browser
async def test_real_pdf_render() -> None:
    from app.apply_engine.form_engine import run_in_own_loop
    from app.resumes.tailor import render_pdf

    r = TailoredResume(name="Asha Rao", contact=["asha@example.com"], headline="Backend Engineer", summary=None,
                       skills=["Python"], experience=[], projects=[], education=[], certifications=[])
    pdf = await asyncio.to_thread(run_in_own_loop, lambda: render_pdf(render_html(r)))
    assert pdf.startswith(b"%PDF") and len(pdf) > 1000
