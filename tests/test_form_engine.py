"""Real headless-Chromium tests of the form engine against local fixture forms (never a real job site)."""

import asyncio
import uuid
from pathlib import Path

import pytest

from app.answers.service import normalize_question
from app.apply_engine.answers import AnswerResolver, FormField
from app.apply_engine.form_engine import apply_via_form, run_in_own_loop
from app.database.models import AnswerBankEntry
from tests.form_server import FormServer

FACTS = {"full_name": "Asha Rao", "first_name": "Asha", "last_name": "Rao", "email": "asha@example.com",
         "phone": "+91 98765 43210", "linkedin": "https://linkedin.com/in/asha", "location": "Bengaluru",
         "years_experience": "4.5", "notice_period": "30 days"}


def bank(*pairs: tuple[str, str], verified: bool = True) -> list[AnswerBankEntry]:
    return [AnswerBankEntry(id=uuid.uuid4(), user_id=uuid.uuid4(), question=q, normalized_question=normalize_question(q),
                            answer=a, is_verified=verified) for q, a in pairs]


BANK = bank(("Are you legally authorized to work in India?", "Yes"), ("Willing to relocate?", "No"))


def _browser_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


browser = pytest.mark.skipif(not _browser_available(), reason="Playwright Chromium not installed")


async def run(url: str, resolver: AnswerResolver, resume: Path, dry_run: bool):  # noqa: ANN201
    return await asyncio.to_thread(run_in_own_loop, lambda: apply_via_form(
        url, resolver, resume, dry_run=dry_run, page_timeout=15, confirm_timeout=5))


@pytest.fixture
def resume(tmp_path: Path) -> Path:
    p = tmp_path / "Asha Rao CV.pdf"
    p.write_bytes(b"%PDF-1.4\nresume\n%%EOF\n")
    return p


# ---------------------------------------------------------------- resolver (no browser)
def test_resolver_uses_only_verified_sources() -> None:
    fields = [FormField("a", "First Name", "text", True), FormField("b", "Email", "email", True),
              FormField("c", "Resume/CV", "file", True), FormField("d", "Gender", "select", False,
                                                                   ["Male", "Female", "Decline to self-identify"]),
              FormField("e", "Race", "select", True, ["A", "B", "I don't wish to answer"]),
              FormField("f", "Veteran status", "select", True, ["Yes", "No"]),
              FormField("g", "Are you legally authorized to work in India?", "select", True, ["Yes", "No"]),
              FormField("h", "I agree to the privacy policy", "checkbox", True),
              FormField("i", "Why do you want to join us?", "textarea", True),
              FormField("j", "Twitter handle", "text", False),
              FormField("k", "Expected salary", "text", True),
              FormField("l", "Cover letter", "file", False)]
    unverified = bank(("Why do you want to join us?", "Because"), verified=False)
    res = AnswerResolver(FACTS, BANK + unverified).resolve(fields)
    filled = {f.key: (f.value, f.source) for f in res.fills}
    assert filled["a"] == ("Asha", "profile:first_name") and filled["b"][0] == "asha@example.com"
    assert filled["c"] == ("<resume>", "resume") and res.resume_field == "c"
    assert filled["e"] == ("I don't wish to answer", "decline_option")  # required + has a decline option
    assert filled["g"] == ("Yes", "answer_bank")
    pending = {q.key: q.reason for q in res.pending}
    assert "demographic" in pending["f"]          # required, no decline option -> only you can answer
    assert "Consent required" in pending["h"]     # never ticks consent on its own
    assert "i" in pending                          # unverified bank answers are ignored
    assert "k" in pending                          # no expected salary in the verified facts
    assert {"Gender", "Twitter handle", "Cover letter"} <= set(res.skipped_optional)

    consent = AnswerResolver(FACTS, bank(("I agree to the privacy policy", "yes"))).resolve([fields[7]])
    assert consent.fills[0].source == "consent:answer_bank"  # you approved this exact wording before


# ---------------------------------------------------------------- browser
@browser
async def test_dry_run_fills_but_never_submits(resume: Path) -> None:
    with FormServer() as srv:
        result = await run(f"{srv.base}/form", AnswerResolver(FACTS, BANK), resume, dry_run=True)
        assert result.outcome == "DRY_RUN_FILLED" and result.screenshot and result.screenshot[:4] == b"\x89PNG"
        assert srv.submissions == []
        assert {f.label for f in result.fields} >= {"First Name", "Email", "Resume/CV", "Willing to relocate?"}


@browser
async def test_submit_with_confirmation_and_apply_link(resume: Path) -> None:
    with FormServer() as srv:
        result = await run(f"{srv.base}/job", AnswerResolver(FACTS, BANK), resume, dry_run=False)
        assert result.outcome == "SUBMITTED_CONFIRMED", result.message
        assert "Thank you for applying" in (result.confirmation_text or "")
        assert any("Apply" in s for s in result.steps)
        sent = srv.submissions[0]["fields"]
        assert sent["first_name"] == "Asha" and sent["last_name"] == "Rao" and sent["email"] == "asha@example.com"
        assert sent["auth"] == "Yes" and sent["relocate"] == "no"
        assert sent["gender"] == ""                                     # optional demographic left blank
        assert sent["resume"]["filename"] == "Asha Rao CV.pdf"
        assert sent["resume"]["bytes"] == resume.read_bytes()           # the original file, unchanged


@browser
@pytest.mark.parametrize("path,outcome", [("/captcha", "BLOCKED_CAPTCHA"), ("/login", "BLOCKED_LOGIN"),
                                          ("/question", "NEEDS_INPUT")])
async def test_stops_before_submitting(resume: Path, path: str, outcome: str) -> None:
    with FormServer() as srv:
        result = await run(f"{srv.base}{path}", AnswerResolver(FACTS, BANK), resume, dry_run=False)
        assert result.outcome == outcome, result.message
        assert srv.submissions == []  # nothing was sent
        if outcome == "NEEDS_INPUT":
            assert [q.label for q in result.resolution.pending] == ["Why do you want to join us?"]


@browser
async def test_no_confirmation_and_validation_errors_are_not_success(resume: Path) -> None:
    with FormServer() as srv:
        silent = await run(f"{srv.base}/silent-form", AnswerResolver(FACTS, BANK), resume, dry_run=False)
        assert silent.outcome == "SUBMITTED_UNCONFIRMED"
        invalid = await run(f"{srv.base}/validation", AnswerResolver(FACTS, BANK), resume, dry_run=False)
        assert invalid.outcome == "VALIDATION_ERROR"


async def assist(url: str, resolver: AnswerResolver, resume: Path, wait: float):  # noqa: ANN201
    from app.apply_engine.form_engine import assist_via_form

    return await asyncio.to_thread(run_in_own_loop, lambda: assist_via_form(
        url, resolver, resume, headless=True, wait_seconds=wait, page_timeout=15))


@browser
async def test_assisted_mode_prefills_and_waits_for_the_person(resume: Path) -> None:
    with FormServer() as srv:
        # The person submits (timer) after solving the CAPTCHA: recorded as confirmed.
        done = await assist(f"{srv.base}/assist-user", AnswerResolver(FACTS, BANK), resume, wait=20)
        assert done.outcome == "SUBMITTED_CONFIRMED" and "Thank you" in (done.confirmation_text or "")
        sent = srv.submissions[0]["fields"]
        assert sent["first_name"] == "Asha" and sent["resume"]["bytes"] == resume.read_bytes()  # pre-filled by us

        # Nobody submits: we never click submit ourselves, so nothing is sent.
        srv.submissions.clear()
        idle = await assist(f"{srv.base}/captcha", AnswerResolver(FACTS, BANK), resume, wait=3)
        assert idle.outcome == "ASSIST_TIMEOUT" and srv.submissions == []
        assert any("CAPTCHA" in s for s in idle.steps)


@browser
async def test_finds_forms_without_form_element(resume: Path) -> None:
    with FormServer() as srv:
        result = await run(f"{srv.base}/spa", AnswerResolver(FACTS, BANK), resume, dry_run=True)
        assert result.outcome == "DRY_RUN_FILLED", result.message
        assert {f.label for f in result.fields} >= {"Full name", "Email", "Resume"}
