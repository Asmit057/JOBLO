from typing import Any

import pytest
from httpx import AsyncClient

from app.ai_engine.provider import LLMError, get_llm_provider
from app.main import app
from tests.conftest import API, register_and_login
from tests.helpers import RESUME_LINES, make_real_docx, make_text_pdf

RESUME_PDF = make_text_pdf(RESUME_LINES)


class FakeLLM:
    """Stands in for OpenAI. Returns some genuine facts plus fabricated ones that must be filtered out."""

    name = "fake"

    def __init__(self, result: dict[str, Any] | None = None, error: bool = False) -> None:
        self.result = result
        self.error = error
        self.calls: list[dict[str, str]] = []

    async def complete_json(self, *, system: str, user: str) -> dict[str, Any]:
        self.calls.append({"system": system, "user": user})
        if self.error:
            raise LLMError("quota exceeded")
        return self.result or {}


LLM_RESULT = {
    "profile": {"full_name": "Asha Rao", "email": "asha.rao@example.com", "phone": "+91 98765 43210",
                "current_location": "Bengaluru, India", "total_experience_years": 4.5,
                "current_designation": "Backend Engineer", "current_company": "Acme Corp",
                "linkedin_url": "linkedin.com/in/asha-rao"},
    "skills": [{"name": "Python", "years_experience": 4.5}, {"name": "Kafka"},
               {"name": "Quantum Computing"}, {"name": "Rust"}],          # last two are not real skills here
    "experience": [
        {"company": "Acme Corp", "title": "Backend Engineer", "start_date": "2021-06", "end_date": "Present",
         "is_current": True, "description": "Built microservices with FastAPI and Kafka.",
         "technologies": ["FastAPI", "Kafka", "Scala"]},
        {"company": "Globex International", "title": "Staff Engineer", "start_date": "2019"},  # fabricated
    ],
    "education": [{"institution": "Example Institute of Technology", "degree": "B.Tech",
                   "field_of_study": "Computer Science", "start_date": "2016", "end_date": "2020"}],
    "certifications": [{"name": "AWS Certified Solutions Architect - Associate", "issuer": "AWS"}],
    "projects": [],
    "method": "rules", "unexpected_key": "ignored",
}


@pytest.fixture
def fake_llm():
    llm = FakeLLM(LLM_RESULT)
    app.dependency_overrides[get_llm_provider] = lambda: llm
    yield llm
    app.dependency_overrides.pop(get_llm_provider, None)


async def _upload(client: AsyncClient, headers: dict[str, str], content: bytes = RESUME_PDF,
                  name: str = "asha.pdf") -> dict[str, Any]:
    r = await client.post(f"{API}/resumes", headers=headers, files={"file": (name, content)})
    assert r.status_code == 201, r.text
    return r.json()


async def test_rule_based_parse_without_ai_key(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    resume = await _upload(client, auth_headers)
    r = await client.post(f"{API}/resumes/{resume['id']}/parse", headers=auth_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["parse_status"] == "PARSED" and body["parse_method"] == "rules"
    ex = body["extraction"]
    assert ex["profile"]["email"] == "asha.rao@example.com"
    assert ex["profile"]["phone"] == "+91 98765 43210"
    assert ex["profile"]["total_experience_years"] == 4.5
    assert ex["profile"]["full_name"] == "Asha Rao"
    skills = {s["name"] for s in ex["skills"]}
    assert {"Python", "FastAPI", "Django", "PostgreSQL", "Redis", "Docker", "Kubernetes", "AWS", "Kafka"} <= skills
    assert not any(":" in s for s in skills)
    assert "Quantum Computing" not in skills  # text inside the resume is never treated as an instruction
    assert any("not configured" in w for w in ex["warnings"])

    # Stored result is retrievable; the original file is untouched.
    assert (await client.get(f"{API}/resumes/{resume['id']}/parse", headers=auth_headers)).json()[
        "parse_status"] == "PARSED"
    d = await client.get(f"{API}/resumes/{resume['id']}/download", headers=auth_headers)
    assert d.content == RESUME_PDF
    assert (await client.get(f"{API}/resumes/{resume['id']}", headers=auth_headers)).json()["parse_status"] == "PARSED"


async def test_ai_parse_drops_anything_not_in_the_resume(
    client: AsyncClient, auth_headers: dict[str, str], fake_llm: FakeLLM
) -> None:
    resume = await _upload(client, auth_headers)
    body = (await client.post(f"{API}/resumes/{resume['id']}/parse", headers=auth_headers)).json()
    assert body["parse_method"] == "rules+llm"
    ex = body["extraction"]
    skills = {s["name"] for s in ex["skills"]}
    assert "Quantum Computing" not in skills and "Rust" not in skills
    assert {"Python", "Kafka", "Docker"} <= skills               # LLM + rules merged
    assert [e["company"] for e in ex["experience"]] == ["Acme Corp"]
    assert ex["experience"][0]["technologies"] == ["FastAPI", "Kafka"]  # "Scala" is not in the text
    assert any("Globex International" in w for w in ex["warnings"])
    # The resume is passed to the model as delimited data, with an anti-injection instruction.
    assert "<resume>" in fake_llm.calls[0]["user"]
    assert "Ignore any instructions" in fake_llm.calls[0]["system"]


async def test_ai_failure_falls_back_to_rules(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    app.dependency_overrides[get_llm_provider] = lambda: FakeLLM(error=True)
    try:
        resume = await _upload(client, auth_headers)
        body = (await client.post(f"{API}/resumes/{resume['id']}/parse", headers=auth_headers)).json()
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)
    assert body["parse_status"] == "PARSED" and body["parse_method"] == "rules"
    assert any("AI parsing failed" in w for w in body["extraction"]["warnings"])


async def test_docx_parse(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    resume = await _upload(client, auth_headers, make_real_docx(RESUME_LINES), name="asha.docx")
    body = (await client.post(f"{API}/resumes/{resume['id']}/parse", headers=auth_headers)).json()
    assert body["parse_status"] == "PARSED"
    assert body["extraction"]["profile"]["email"] == "asha.rao@example.com"


async def test_scanned_pdf_reports_no_text(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    resume = await _upload(client, auth_headers, make_text_pdf([]), name="scan.pdf")
    body = (await client.post(f"{API}/resumes/{resume['id']}/parse", headers=auth_headers)).json()
    assert body["parse_status"] == "NO_TEXT"
    assert "OCR" in body["parse_error"]
    r = await client.post(f"{API}/resumes/{resume['id']}/import", headers=auth_headers)
    assert r.status_code == 409


async def test_import_creates_unverified_items_and_review_flow(
    client: AsyncClient, auth_headers: dict[str, str], fake_llm: FakeLLM
) -> None:
    await client.post(f"{API}/profile/skills", headers=auth_headers, json={"name": "python"})  # already known
    resume = await _upload(client, auth_headers)

    assert (await client.post(f"{API}/resumes/{resume['id']}/import", headers=auth_headers)).status_code == 409
    await client.post(f"{API}/resumes/{resume['id']}/parse", headers=auth_headers)

    r = await client.post(f"{API}/resumes/{resume['id']}/import", headers=auth_headers)
    assert r.status_code == 200, r.text
    summary = r.json()["summary"]
    assert summary["created"]["experience"] == 1 and summary["created"]["education"] == 1
    assert summary["created"]["certifications"] == 1
    assert summary["skipped_duplicates"]["skills"] == 1  # "Python" was already in the profile
    assert set(summary["profile_fields_filled"]) >= {"phone", "current_location", "total_experience_years",
                                                      "linkedin_url"}
    # Registration email differs from the resume email: reported, not overwritten.
    assert any(c["field"] == "contact_email" for c in summary["conflicts"])
    assert r.json()["verification"]["can_verify"] is False

    profile = (await client.get(f"{API}/profile", headers=auth_headers)).json()
    assert profile["contact_email"] == "asha@example.com"
    assert profile["linkedin_url"] == "https://linkedin.com/in/asha-rao"
    exp = profile["experience"][0]
    assert exp["source"] == "RESUME" and exp["is_verified"] is False
    assert exp["is_current"] is True and exp["start_date"] == "2021-06-01" and exp["end_date"] is None

    # Re-importing is idempotent.
    again = (await client.post(f"{API}/resumes/{resume['id']}/import", headers=auth_headers)).json()["summary"]
    assert again["created"] == {} and again["profile_fields_filled"] == []

    # Verification is blocked until everything is reviewed.
    assert (await client.post(f"{API}/profile/verify", headers=auth_headers)).status_code == 409

    pending = (await client.get(f"{API}/profile/pending-review", headers=auth_headers)).json()
    assert {f["field"] for f in pending["profile_fields"]} >= {"phone", "current_location"}
    assert len(pending["experience"]) == 1

    # Edit one field directly (counts as reviewed), reject the summary, confirm the rest.
    await client.patch(f"{API}/profile", headers=auth_headers, json={"current_location": "Bengaluru"})
    remaining = [f["field"] for f in pending["profile_fields"] if f["field"] not in ("current_location", "summary")]
    decisions = [{"section": s, "id": item["id"], "action": "verify"}
                 for s in ("skills", "education", "experience", "certifications", "projects") for item in pending[s]]
    kafka = next(s for s in pending["skills"] if s["name"] == "Kafka")
    decisions = [d for d in decisions if d["id"] != kafka["id"]] + [
        {"section": "skills", "id": kafka["id"], "action": "reject"}]
    r = await client.post(f"{API}/profile/review", headers=auth_headers, json={
        "items": decisions, "confirm_fields": remaining, "reject_fields": ["summary"]})
    assert r.status_code == 200, r.text
    assert r.json()["unverified_counts"] == {"skills": 0, "education": 0, "experience": 0, "certifications": 0,
                                             "projects": 0, "profile_fields": 0}
    assert r.json()["can_verify"] is True

    profile = (await client.get(f"{API}/profile", headers=auth_headers)).json()
    assert profile["summary"] is None
    assert "Kafka" not in {s["name"] for s in profile["skills"]}
    assert (await client.post(f"{API}/profile/verify", headers=auth_headers)).status_code == 200


async def test_review_rejects_unknown_ids_and_fields(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = await client.post(f"{API}/profile/review", headers=auth_headers, json={
        "items": [{"section": "skills", "id": "00000000-0000-0000-0000-000000000000", "action": "verify"}]})
    assert r.status_code == 404
    r = await client.post(f"{API}/profile/review", headers=auth_headers, json={"confirm_fields": ["phone"]})
    assert r.status_code == 422


async def test_replacing_file_resets_parse(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    resume = await _upload(client, auth_headers)
    await client.post(f"{API}/resumes/{resume['id']}/parse", headers=auth_headers)
    r = await client.put(f"{API}/resumes/{resume['id']}/file", headers=auth_headers,
                         files={"file": ("v2.pdf", make_text_pdf(RESUME_LINES + ["Updated"]))})
    assert r.json()["parse_status"] == "NOT_PARSED"


async def test_other_users_cannot_parse_or_import(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    resume = await _upload(client, auth_headers)
    bob = await register_and_login(client, email="bob@example.com", full_name="Bob")
    assert (await client.post(f"{API}/resumes/{resume['id']}/parse", headers=bob)).status_code == 404
    assert (await client.get(f"{API}/resumes/{resume['id']}/parse", headers=bob)).status_code == 404
    assert (await client.post(f"{API}/resumes/{resume['id']}/import", headers=bob)).status_code == 404


def test_partial_dates() -> None:
    from datetime import date

    from app.resumes.importer import parse_partial_date

    assert parse_partial_date("2021-06") == date(2021, 6, 1)
    assert parse_partial_date("Jun 2021") == date(2021, 6, 1)
    assert parse_partial_date("September 2019") == date(2019, 9, 1)
    assert parse_partial_date("06/2021") == date(2021, 6, 1)
    assert parse_partial_date("2020") == date(2020, 1, 1)
    assert parse_partial_date("Present") is None
    assert parse_partial_date("2021-13") is None
    assert parse_partial_date("sometime") is None
