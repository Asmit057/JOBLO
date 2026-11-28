"""Job-specific resumes from VERIFIED profile facts only.

What tailoring does: re-order skills (the job's required ones first), order each role's achievements and the
projects by relevance to the job, put relevant certifications first. What it never does: add, rephrase or invent a
skill, title, employer, date, metric or sentence. `assert_grounded` re-checks every string against the profile.
"""

import hashlib
import html
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from app.ai_engine.skill_extractor import canonical_skill, mentioned_in
from app.database.models import CandidateProfile


@dataclass
class TailoredResume:
    name: str
    contact: list[str]
    headline: str | None
    summary: str | None
    skills: list[str]
    experience: list[dict[str, Any]]
    projects: list[dict[str, Any]]
    education: list[dict[str, Any]]
    certifications: list[dict[str, Any]]
    changes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class UngroundedContentError(ValueError):
    """Raised if anything in the tailored resume isn't present in the verified profile (should never happen)."""


def _period(start: date | None, end: date | None, current: bool = False) -> str:
    fmt = lambda d: d.strftime("%b %Y") if d else ""  # noqa: E731
    if current:
        return f"{fmt(start)} - Present".strip(" -")
    return " - ".join(x for x in (fmt(start), fmt(end)) if x)


def _relevance(text: str, job_skills: list[str], job_text: str) -> int:
    score = sum(3 for s in job_skills if mentioned_in(s, text))
    words = {w for w in re.findall(r"[a-z]{4,}", text.lower())}
    return score + len(words & set(re.findall(r"[a-z]{4,}", job_text.lower()))) // 3


def profile_fingerprint(profile: CandidateProfile) -> str:
    data = {
        "p": [profile.full_name, profile.contact_email, profile.phone, profile.current_location, profile.summary,
              profile.current_designation, profile.linkedin_url, profile.github_url, profile.portfolio_url,
              sorted(profile.unverified_fields or [])],
        "s": sorted((s.name, s.is_verified) for s in profile.skills),
        "e": sorted((str(e.id), str(e.updated_at), e.is_verified) for e in profile.experience),
        "pr": sorted((str(p.id), str(p.updated_at), p.is_verified) for p in profile.projects),
        "ed": sorted((str(e.id), str(e.updated_at), e.is_verified) for e in profile.education),
        "c": sorted((str(c.id), str(c.updated_at), c.is_verified) for c in profile.certifications),
    }
    return hashlib.sha256(json.dumps(data, default=str).encode()).hexdigest()


def tailor(profile: CandidateProfile, *, job_title: str, job_description: str, required: list[str],
           preferred: list[str]) -> TailoredResume:
    pending = set(profile.unverified_fields or [])
    get = lambda f: None if f in pending else getattr(profile, f)  # noqa: E731
    job_text = f"{job_title}\n{job_description}"
    job_skills = list(dict.fromkeys(canonical_skill(s) for s in required + preferred))
    changes: list[str] = []

    # Skills: verified only, the job's required skills first, then preferred, then the rest (original order).
    skills = [s.name for s in profile.skills if s.is_verified]
    rank = {s.lower(): i for i, s in enumerate(job_skills)}
    ordered = sorted(skills, key=lambda n: (rank.get(canonical_skill(n).lower(), 999), skills.index(n)))
    matched = [n for n in ordered if canonical_skill(n).lower() in rank]
    if matched:
        changes.append("Skills relevant to this job listed first: " + ", ".join(matched[:8]))

    experience = []
    for e in sorted((e for e in profile.experience if e.is_verified),
                    key=lambda e: (e.is_current, e.end_date or date.max, e.start_date or date.min), reverse=True):
        achievements = list(e.achievements or [])
        by_relevance = sorted(achievements, key=lambda a: -_relevance(a, job_skills, job_text))
        if by_relevance != achievements:
            changes.append(f"Most relevant achievements first at {e.company}")
        techs = sorted(e.technologies or [], key=lambda t: rank.get(canonical_skill(t).lower(), 999))
        experience.append({"title": e.title, "company": e.company, "location": e.location,
                           "period": _period(e.start_date, e.end_date, e.is_current), "description": e.description,
                           "achievements": by_relevance, "technologies": techs})

    projects_all = [p for p in profile.projects if p.is_verified]
    projects_sorted = sorted(projects_all, key=lambda p: -_relevance(f"{p.name} {p.description or ''} "
                                                                    f"{' '.join(p.technologies or [])}",
                                                                    job_skills, job_text))
    if [p.id for p in projects_sorted] != [p.id for p in projects_all]:
        changes.append("Projects ordered by relevance to this job")
    projects = [{"name": p.name, "description": p.description, "technologies": list(p.technologies or []),
                 "url": p.url} for p in projects_sorted[:5]]

    certs = sorted((c for c in profile.certifications if c.is_verified),
                   key=lambda c: -_relevance(f"{c.name} {c.issuer or ''}", job_skills, job_text))
    education = [{"degree": e.degree, "field_of_study": e.field_of_study, "institution": e.institution,
                  "period": _period(e.start_date, e.end_date), "grade": e.grade}
                 for e in sorted((e for e in profile.education if e.is_verified),
                                 key=lambda e: e.end_date or date.max, reverse=True)]

    contact = [x for x in (get("contact_email"), get("phone"), get("current_location"), get("linkedin_url"),
                           get("github_url"), get("portfolio_url")) if x]
    resume = TailoredResume(
        name=profile.full_name, contact=contact, headline=get("current_designation"), summary=get("summary"),
        skills=ordered, experience=experience, projects=projects, education=education,
        certifications=[{"name": c.name, "issuer": c.issuer, "date": c.issue_date.strftime("%b %Y")
                         if c.issue_date else None} for c in certs],
        changes=changes or ["No re-ordering needed: your profile already leads with what this job asks for"],
    )
    assert_grounded(resume, profile)
    return resume


def _profile_strings(profile: CandidateProfile) -> set[str]:
    out: set[str] = set()

    def add(*values: Any) -> None:
        for v in values:
            if isinstance(v, list):
                add(*v)
            elif v not in (None, ""):
                out.add(str(v))

    add(profile.full_name, profile.contact_email, profile.phone, profile.current_location, profile.summary,
        profile.current_designation, profile.linkedin_url, profile.github_url, profile.portfolio_url)
    for s in profile.skills:
        add(s.name)
    for e in profile.experience:
        add(e.title, e.company, e.location, e.description, e.achievements, e.technologies)
    for p in profile.projects:
        add(p.name, p.description, p.technologies, p.url)
    for e in profile.education:
        add(e.degree, e.field_of_study, e.institution, e.grade)
    for c in profile.certifications:
        add(c.name, c.issuer)
    return out


def assert_grounded(resume: TailoredResume, profile: CandidateProfile) -> None:
    allowed = _profile_strings(profile)
    generated: list[str] = [resume.name, *resume.contact, *(x for x in (resume.headline, resume.summary) if x),
                            *resume.skills]
    for e in resume.experience:
        generated += [x for x in (e["title"], e["company"], e["location"], e["description"]) if x]
        generated += e["achievements"] + e["technologies"]
    for p in resume.projects:
        generated += [x for x in (p["name"], p["description"], p["url"]) if x] + p["technologies"]
    for e in resume.education:
        generated += [x for x in (e["degree"], e["field_of_study"], e["institution"], e["grade"]) if x]
    for c in resume.certifications:
        generated += [x for x in (c["name"], c["issuer"]) if x]
    missing = [g for g in generated if g not in allowed]
    if missing:
        raise UngroundedContentError(f"Not in your verified profile: {missing[:3]}")


# ---------------------------------------------------------------- rendering
_CSS = """
body { font-family: 'Segoe UI', Arial, sans-serif; color: #1f2933; font-size: 10.5pt; margin: 0; }
.page { padding: 28px 40px; }
h1 { font-size: 22pt; margin: 0; color: #102a43; }
.headline { font-size: 11.5pt; color: #486581; margin: 2px 0 6px; }
.contact { font-size: 9.5pt; color: #52606d; }
h2 { font-size: 11pt; text-transform: uppercase; letter-spacing: .08em; color: #243b53; border-bottom: 1.5px solid #bcccdc;
     padding-bottom: 3px; margin: 16px 0 8px; }
.role { margin-bottom: 10px; } .role-head { display: flex; justify-content: space-between; font-weight: 600; }
.muted { color: #627d98; font-weight: 400; } ul { margin: 4px 0 0 18px; padding: 0; } li { margin: 2px 0; }
.skills span { display: inline-block; background: #f0f4f8; border-radius: 3px; padding: 1px 6px; margin: 2px 3px 2px 0; }
.tech { font-size: 9pt; color: #627d98; margin-top: 3px; }
"""


def render_html(r: TailoredResume) -> str:
    e = html.escape
    parts = [f"<!doctype html><html><head><meta charset='utf-8'><title>{e(r.name)}</title><style>{_CSS}</style>"
             "</head><body><div class='page'>", f"<h1>{e(r.name)}</h1>"]
    if r.headline:
        parts.append(f"<div class='headline'>{e(r.headline)}</div>")
    parts.append(f"<div class='contact'>{' &middot; '.join(e(c) for c in r.contact)}</div>")
    if r.summary:
        parts.append(f"<h2>Summary</h2><p>{e(r.summary)}</p>")
    if r.skills:
        parts.append("<h2>Skills</h2><div class='skills'>" + "".join(f"<span>{e(s)}</span>" for s in r.skills)
                     + "</div>")
    if r.experience:
        parts.append("<h2>Experience</h2>")
        for x in r.experience:
            where = ", ".join(e(v) for v in (x["company"], x["location"]) if v)
            parts.append(f"<div class='role'><div class='role-head'><span>{e(x['title'])} "
                         f"<span class='muted'>&middot; {where}</span></span><span class='muted'>{e(x['period'])}"
                         "</span></div>")
            if x["description"]:
                parts.append(f"<div>{e(x['description'])}</div>")
            if x["achievements"]:
                parts.append("<ul>" + "".join(f"<li>{e(a)}</li>" for a in x["achievements"]) + "</ul>")
            if x["technologies"]:
                parts.append(f"<div class='tech'>{e(', '.join(x['technologies']))}</div>")
            parts.append("</div>")
    if r.projects:
        parts.append("<h2>Projects</h2>")
        for p in r.projects:
            parts.append(f"<div class='role'><div class='role-head'><span>{e(p['name'])}</span>"
                         f"<span class='muted'>{e(p['url'] or '')}</span></div>")
            if p["description"]:
                parts.append(f"<div>{e(p['description'])}</div>")
            if p["technologies"]:
                parts.append(f"<div class='tech'>{e(', '.join(p['technologies']))}</div>")
            parts.append("</div>")
    if r.education:
        parts.append("<h2>Education</h2>")
        for x in r.education:
            degree = ", ".join(e(v) for v in (x["degree"], x["field_of_study"]) if v)
            extra = f" &middot; {e(x['grade'])}" if x["grade"] else ""
            parts.append(f"<div class='role'><div class='role-head'><span>{degree} <span class='muted'>&middot; "
                         f"{e(x['institution'])}{extra}</span></span><span class='muted'>{e(x['period'])}</span>"
                         "</div></div>")
    if r.certifications:
        parts.append("<h2>Certifications</h2><ul>" + "".join(
            f"<li>{e(c['name'])}" + (f" &middot; {e(c['issuer'])}" if c["issuer"] else "")
            + (f" ({e(c['date'])})" if c["date"] else "") + "</li>" for c in r.certifications) + "</ul>")
    parts.append("</div></body></html>")
    return "".join(parts)


async def render_pdf(page_html: str) -> bytes:
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content(page_html, wait_until="load")
            return await page.pdf(format="A4", print_background=True,
                                  margin={"top": "10mm", "bottom": "10mm", "left": "8mm", "right": "8mm"})
        finally:
            await browser.close()
