"""Transparent job matching.

The score is a weighted average of independent components (weights come from the user's settings):

    skills          verified skills vs the job's required (full weight) and preferred (half weight) skills
    experience      verified total years vs the stated (or title-implied) range
    semantic        role-title similarity + description similarity (embeddings, or TF-IDF without an AI key)
    location        remote/on-site/city fit against the user's preferences
    employment_type full-time/contract/... fit
    salary          the job's stated pay vs the user's floor (same currency only)

A component with no information (e.g. salary not stated) is left out and the remaining weights are re-scaled,
which lowers the reported confidence. Only verified profile data is used, so nothing is invented.
"""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from rapidfuzz import fuzz

from app.ai_engine.jd_analyzer import EDUCATION_RANK, JobRequirements, education_level
from app.ai_engine.skill_extractor import canonical_skill
from app.job_sources.location import REGION_COUNTRIES, _countries_in, _has, _regions_in, location_matches

SCORING_VERSION = "4.3"
COMPONENT_LABELS = {
    "skills": "Skills", "experience": "Experience", "semantic": "Role & description similarity",
    "location": "Location", "employment_type": "Employment type", "salary": "Salary",
}
_GENERIC_TITLE_WORDS = {"senior", "sr", "junior", "jr", "lead", "staff", "principal", "engineer", "developer",
                        "ii", "iii", "iv", "i", "associate", "specialist", "intern", "trainee", "manager", "head",
                        "and", "of", "the", "for", "with", "remote", "hybrid", "f", "m", "d", "w", "x", "global"}
ROLE_FAMILIES: dict[str, tuple[str, ...]] = {
    "software": ("software", "backend", "back end", "back-end", "server side", "api", "python", "java", "golang",
                 "node", "nodejs", "full stack", "fullstack", "full-stack", "sde", "swe", "sdk",
                 "django", "fastapi", "spring", ".net", "c++", "rust", "scala", "kotlin", "ruby", "php",
                 "programmer", "web developer", "microservices", "distributed systems"),
    "frontend": ("frontend", "front end", "front-end", "ui engineer", "react", "angular", "vue", "javascript",
                 "typescript", "web developer"),
    "mobile": ("android", "ios", "mobile", "flutter", "react native"),
    "devops": ("devops", "sre", "site reliability", "infrastructure", "platform", "cloud", "kubernetes",
               "systems engineer", "production engineer"),
    "data_eng": ("data engineer", "etl", "data platform", "big data", "spark", "pipeline"),
    "data_analysis": ("analyst", "analytics", "business intelligence", "bi developer", "insights"),
    "ml": ("machine learning", "ml", "ai engineer", "data scientist", "deep learning", "nlp", "llm",
           "applied scientist", "research scientist", "ai "),
    "qa": ("qa", "quality assurance", "test", "sdet", "automation engineer"),
    "security": ("security", "appsec", "infosec", "penetration", "soc analyst"),
}
# Families close enough that one is a reasonable alternative to the other.
_ADJACENT = {frozenset(("software", "devops")), frozenset(("software", "frontend")),
             frozenset(("software", "data_eng")), frozenset(("ml", "data_eng")), frozenset(("ml", "software"))}
MIN_SKILL_EVIDENCE = 3
ROLE_CAP_BELOW = 0.45   # title similarity under this -> clearly a different role
ROLE_CAP = 45           # ...and the overall score is capped here (shown in the explanation)

_SENIORITY_YEARS = {"INTERN": (0, 1), "JUNIOR": (0, 2), "SENIOR": (5, None), "LEAD": (6, None), "STAFF": (8, None),
                    "PRINCIPAL": (10, None), "MANAGER": (6, None), "DIRECTOR": (10, None)}
_CITY_ALIASES = {"bengaluru": "bangalore", "gurugram": "gurgaon", "new delhi": "delhi", "bombay": "mumbai",
                 "madras": "chennai", "trivandrum": "thiruvananthapuram", "mysuru": "mysore", "cochin": "kochi"}
_PERIOD_FACTOR = {"YEAR": 1, "MONTH": 12, "HOUR": 2080, None: 1}


@dataclass
class Candidate:
    skills: dict[str, str]                    # canonical lower -> display name (verified only)
    years: float | None
    education: str | None                     # highest verified degree level
    titles: list[str]                         # desired titles + current designation
    markets: list[str]
    remote_countries: list[str]
    preferred_locations: list[str]
    remote_preference: str
    employment_types: list[str]
    salary_floor: int | None
    salary_currency: str | None
    profile_text: str
    profile_verified: bool

    def fingerprint(self) -> str:
        data = asdict(self)
        data["skills"] = sorted(data["skills"])
        return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


@dataclass
class JobInput:
    title: str
    description: str
    location: str | None
    is_remote: bool
    workplace_type: str
    employment_type: str | None
    salary_min: int | None
    salary_max: int | None
    salary_currency: str | None
    salary_period: str | None
    requirements: JobRequirements
    description_similarity: float | None = None
    similarity_method: str = "none"


@dataclass
class Component:
    score: float | None          # 0..1, or None when there isn't enough information
    summary: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class MatchResult:
    components: dict[str, Component]
    matched_skills: list[str]
    missing_skills: list[str]
    missing_preferred_skills: list[str]
    experience_fit: str
    location_fit: str
    education_fit: str
    highlights: list[str]
    gaps: list[str]

    def breakdown(self) -> dict[str, Any]:
        return {
            "version": SCORING_VERSION,
            "components": {k: {"label": COMPONENT_LABELS[k], "score": None if c.score is None else round(c.score, 3),
                               "summary": c.summary, "details": c.details} for k, c in self.components.items()},
            "missing_preferred_skills": self.missing_preferred_skills,
            "highlights": self.highlights,
            "gaps": self.gaps,
        }


# ---------------------------------------------------------------- weighting
def weighted_total(component_scores: dict[str, float | None], weights: dict[str, int],
                   role_cap: int | None = None) -> tuple[int | None, str, dict]:
    """Return (score 0-100, confidence, contributions). Unknown components are excluded and weights re-scaled.

    role_cap: when the job title is clearly a different role from the user's targets, the score is capped.
    """
    known = {k: s for k, s in component_scores.items() if s is not None and weights.get(k, 0) > 0}
    total_weight = sum(w for k, w in weights.items() if k in component_scores and w > 0)
    known_weight = sum(weights[k] for k in known)
    if not known_weight:
        return None, "LOW", {}
    contributions = {k: round(100 * weights[k] * s / known_weight, 1) for k, s in known.items()}
    score = round(sum(weights[k] * s for k, s in known.items()) / known_weight * 100)
    if role_cap is not None and score > role_cap:
        contributions["role_cap"] = round(role_cap - score, 1)
        score = role_cap
    coverage = known_weight / total_weight if total_weight else 0
    confidence = "HIGH" if coverage >= 0.8 else "MEDIUM" if coverage >= 0.5 else "LOW"
    return score, confidence, contributions


# ---------------------------------------------------------------- components
def _skills(c: Candidate, req: JobRequirements, r: MatchResult) -> Component:
    required = list(dict.fromkeys(canonical_skill(s) for s in req.required_skills))
    preferred = [s for s in dict.fromkeys(canonical_skill(s) for s in req.preferred_skills) if s not in required]
    if not required and not preferred:
        return Component(None, "No recognisable skills listed in the job description")
    have = lambda s: s.lower() in c.skills  # noqa: E731
    m_req = [s for s in required if have(s)]
    m_pref = [s for s in preferred if have(s)]
    r.matched_skills = m_req + m_pref
    r.missing_skills = [s for s in required if not have(s)]
    r.missing_preferred_skills = [s for s in preferred if not have(s)]
    listed = len(required) + 0.5 * len(preferred)
    matched = len(m_req) + 0.5 * len(m_pref)
    moderated = listed < MIN_SKILL_EVIDENCE
    # With fewer than 3 listed skills one mention can't prove a fit: blend toward a neutral 0.5.
    score = (matched + 0.5 * (MIN_SKILL_EVIDENCE - listed)) / MIN_SKILL_EVIDENCE if moderated else matched / listed
    parts = []
    if required:
        parts.append(f"{len(m_req)} of {len(required)} required skills")
    if preferred:
        parts.append(f"{len(m_pref)} of {len(preferred)} nice-to-have skills")
    if r.matched_skills:
        r.highlights.append("Your skills match: " + ", ".join(r.matched_skills[:8]))
    if r.missing_skills:
        r.gaps.append("Missing required skills: " + ", ".join(r.missing_skills[:8]))
    summary = "You have " + " and ".join(parts) + (" (few skills listed, so this counts for less)" if moderated else "")
    return Component(score, summary,
                     {"required": required, "preferred": preferred, "matched": r.matched_skills,
                      "missing_required": r.missing_skills, "missing_preferred": r.missing_preferred_skills})


def _experience(c: Candidate, req: JobRequirements, r: MatchResult) -> Component:
    lo, hi, basis = req.min_years, req.max_years, "stated in the posting"
    if lo is None and hi is None and req.seniority in _SENIORITY_YEARS:
        lo, hi = _SENIORITY_YEARS[req.seniority]
        basis = f"implied by the '{req.seniority.lower()}' title"
    if c.years is None:
        r.experience_fit = "UNKNOWN"
        return Component(None, "Add your verified total experience to compare")
    if lo is None and hi is None:
        r.experience_fit = "NOT_STATED"
        return Component(None, "Experience requirement not stated")
    wanted = f"{lo:g}+ years" if hi is None else f"{lo or 0:g}-{hi:g} years"
    if lo is not None and c.years < lo:
        gap = lo - c.years
        score = max(0.0, 1 - gap / max(lo, 2))
        r.experience_fit = "BELOW"
        r.gaps.append(f"Experience: you have {c.years:g} years; role asks {wanted}")
    elif req.seniority == "INTERN" and c.years >= 2:
        score, r.experience_fit = 0.3, "ABOVE"
        r.gaps.append(f"This is an internship; you have {c.years:g} years of experience")
    elif hi is not None and c.years > hi + 2:
        score, r.experience_fit = (0.4 if c.years > hi + 5 else 0.75), "ABOVE"
        r.gaps.append(f"You may be over-qualified: {c.years:g} years vs {wanted}")
    else:
        score, r.experience_fit = 1.0, "MEETS"
        r.highlights.append(f"Experience fits: {c.years:g} years vs {wanted}")
    return Component(score, f"You have {c.years:g} years; role asks {wanted} ({basis})",
                     {"candidate_years": c.years, "min_years": lo, "max_years": hi, "basis": basis})


def _core_tokens(title: str) -> str:
    words = re.findall(r"[a-z0-9+#.]+", title.lower())
    return " ".join(w for w in words if w not in _GENERIC_TITLE_WORDS)


def role_families(title: str) -> set[str]:
    text = f" {title.lower()} "
    return {fam for fam, terms in ROLE_FAMILIES.items()
            if any(re.search(rf"(?<![a-z]){re.escape(t.strip())}(?![a-z])", text) for t in terms)}


def title_similarity(job_title: str, titles: list[str]) -> float | None:
    if not titles:
        return None
    best = 0.0
    job_core = _core_tokens(job_title)
    job_fams = role_families(job_title)
    for t in titles:
        full = fuzz.token_set_ratio(job_title.lower(), t.lower()) / 100
        core_t = _core_tokens(t)
        core = fuzz.token_set_ratio(job_core, core_t) / 100 if job_core and core_t else full
        score = 0.7 * core + 0.3 * full
        fams = role_families(t)
        if job_fams & fams:
            score = max(score, 0.8)            # same role family, e.g. Software Engineer ~ Backend Engineer
        elif any(frozenset((a, b)) in _ADJACENT for a in job_fams for b in fams):
            score = max(score, 0.55)           # adjacent family, e.g. DevOps for a backend engineer
        best = max(best, score)
    return best


def _semantic(c: Candidate, job: JobInput, r: MatchResult) -> Component:
    t = title_similarity(job.title, c.titles)
    d = job.description_similarity
    if t is None and d is None:
        return Component(None, "Add desired job titles to compare roles")
    parts, values = [], []
    if t is not None:
        values.append(t)
        parts.append(f"title similarity {round(t * 100)}%")
        if t >= 0.8:
            r.highlights.append(f"Role matches your target titles ({', '.join(c.titles[:2])})")
        elif t < ROLE_CAP_BELOW:
            r.gaps.append(f"Different role from your target titles: score capped at {ROLE_CAP}%")
    if d is not None:
        values.append(d)
        parts.append(f"description similarity {round(d * 100)}% ({job.similarity_method})")
    score = 0.65 * t + 0.35 * d if t is not None and d is not None else values[0]
    return Component(score, "; ".join(parts).capitalize(),
                     {"title_similarity": t, "description_similarity": d, "method": job.similarity_method})


def _city(name: str) -> str:
    n = name.lower().strip()
    return _CITY_ALIASES.get(n, n)


def _location(c: Candidate, job: JobInput, r: MatchResult) -> Component:
    text = f" {(job.location or '').lower()} "
    countries = _countries_in(text)
    remote = job.is_remote or job.workplace_type == "REMOTE"
    pref = c.remote_preference
    markets = {m.upper() for m in c.markets}
    # Same rule as discovery, against the user's *current* markets (they may have changed since).
    if job.location and not location_matches(job.location, remote, c.markets, c.remote_countries):
        r.location_fit = "MISMATCH"
        r.gaps.append(f"{job.location} is outside your markets / remote countries")
        return Component(0.0, f"{job.location} is outside your markets and remote countries")
    if remote:
        if pref == "ONSITE":
            r.location_fit = "PREFERENCE_MISMATCH"
            return Component(0.3, "Remote role; you prefer on-site work")
        abroad = [x for x in countries if x in {rc.upper() for rc in c.remote_countries} and x not in markets]
        regions = [g for g in _regions_in(text) if REGION_COUNTRIES[g] & {rc.upper() for rc in c.remote_countries}]
        if (abroad or regions) and not (countries & markets) and not _has(text, ("worldwide", "anywhere", "global")):
            where = ", ".join(abroad or [g.upper() for g in regions])
            r.location_fit = "REMOTE_ABROAD"
            r.gaps.append(f"Remote role limited to {where}: check work authorisation / contractor terms")
            return Component(0.85, f"Remote role restricted to {where} (in your remote countries)")
        r.location_fit = "REMOTE"
        r.highlights.append("Remote role")
        return Component(1.0, "Remote role")
    if not job.location:
        r.location_fit = "UNKNOWN"
        return Component(None, "Location not stated")
    if pref == "REMOTE":
        r.location_fit = "PREFERENCE_MISMATCH"
        r.gaps.append("Not remote, but you prefer remote work")
        return Component(0.2, f"On-site/hybrid in {job.location}; you prefer remote")
    job_cities = {_city(part) for part in re.split(r"[,/;|]| or ", job.location.lower()) if part.strip()}
    if c.preferred_locations:
        wanted = {_city(p) for p in c.preferred_locations}
        if job_cities & wanted or any(w in text for w in wanted):
            r.location_fit = "PREFERRED_CITY"
            r.highlights.append(f"In your preferred location ({job.location})")
            return Component(1.0, f"In a preferred location: {job.location}")
        if countries & markets:
            r.location_fit = "OTHER_CITY"
            r.gaps.append(f"{job.location} is not one of your preferred cities")
            return Component(0.5, f"{job.location}: in your country but not a preferred city")
    elif countries & markets:
        r.location_fit = "IN_MARKET"
        return Component(0.9, f"{job.location} is in your job market")
    r.location_fit = "MISMATCH"
    r.gaps.append(f"Location {job.location} is outside your preferences")
    return Component(0.0, f"{job.location} is outside your preferences")


def _employment(c: Candidate, job: JobInput, r: MatchResult) -> Component:
    if not job.employment_type:
        return Component(None, "Employment type not stated")
    ok = job.employment_type in c.employment_types
    label = job.employment_type.replace("_", " ").lower()
    if not ok:
        r.gaps.append(f"Employment type is {label}")
    return Component(1.0 if ok else 0.0, f"{label.capitalize()} ({'matches' if ok else 'not in'} your preferences)")


def _salary(c: Candidate, job: JobInput, r: MatchResult) -> Component:
    if job.salary_min is None and job.salary_max is None:
        return Component(None, "Salary not stated")
    if c.salary_floor is None:
        return Component(None, "Set your minimum/expected salary to compare")
    if (job.salary_currency or "").upper() != (c.salary_currency or "").upper():
        return Component(None, f"Pay is in {job.salary_currency or 'an unstated currency'}; not compared with "
                               f"your {c.salary_currency} expectation")
    factor = _PERIOD_FACTOR.get(job.salary_period, 1)
    top = (job.salary_max or job.salary_min or 0) * factor
    if top >= c.salary_floor:
        r.highlights.append("Pay meets your expectation")
        return Component(1.0, f"Pays up to {top:,} {c.salary_currency}/year (your floor {c.salary_floor:,})")
    r.gaps.append(f"Pay (up to {top:,}) is below your floor ({c.salary_floor:,})")
    return Component(max(0.0, top / c.salary_floor), f"Pays up to {top:,} {c.salary_currency}/year, below "
                                                     f"your floor of {c.salary_floor:,}")


def _education(c: Candidate, req: JobRequirements, r: MatchResult) -> None:
    needed = req.education_level
    if not needed or needed == "NONE":
        r.education_fit = "NOT_STATED"
    elif not c.education:
        r.education_fit = "UNKNOWN"
    elif EDUCATION_RANK[c.education] >= EDUCATION_RANK[needed]:
        r.education_fit = "MEETS"
    else:
        r.education_fit = "BELOW"
        r.gaps.append(f"Role asks for a {needed.lower()} degree")


def score_job(c: Candidate, job: JobInput) -> MatchResult:
    r = MatchResult(components={}, matched_skills=[], missing_skills=[], missing_preferred_skills=[],
                    experience_fit="UNKNOWN", location_fit="UNKNOWN", education_fit="UNKNOWN", highlights=[], gaps=[])
    req = job.requirements
    r.components["skills"] = _skills(c, req, r)
    r.components["experience"] = _experience(c, req, r)
    r.components["semantic"] = _semantic(c, job, r)
    r.components["location"] = _location(c, job, r)
    r.components["employment_type"] = _employment(c, job, r)
    r.components["salary"] = _salary(c, job, r)
    _education(c, req, r)
    if not c.profile_verified:
        r.gaps.append("Your profile isn't verified yet; auto-apply will wait until it is")
    return r


def explain(score: int | None, confidence: str, breakdown: dict[str, Any], contributions: dict[str, float]) -> str:
    """Plain-English explanation built only from the computed components (no free-form AI text)."""
    if score is None:
        return "Not enough information to score this job yet."
    lines = [f"{score}% match ({confidence.lower()} confidence)."]
    if "role_cap" in contributions:
        lines.append(f"- Capped at {ROLE_CAP}%: the job title is a different role from your target titles "
                     f"(add it to your desired titles if you want such roles)")
    for key, comp in breakdown["components"].items():
        if comp["score"] is None:
            lines.append(f"- {comp['label']}: {comp['summary']} (not counted)")
        else:
            lines.append(f"- {comp['label']}: {comp['summary']} -> {round(comp['score'] * 100)}% "
                         f"(adds {contributions.get(key, 0):g} pts)")
    return "\n".join(lines)


def component_scores(breakdown: dict[str, Any]) -> dict[str, float | None]:
    return {k: v["score"] for k, v in breakdown["components"].items()}


def role_cap_for(breakdown: dict[str, Any]) -> int | None:
    title = (breakdown["components"].get("semantic", {}).get("details") or {}).get("title_similarity")
    return ROLE_CAP if title is not None and title < ROLE_CAP_BELOW else None


def candidate_education_level(degrees: list[str]) -> str | None:
    levels = [lvl for lvl in (education_level(d) for d in degrees) if lvl]
    return max(levels, key=lambda lvl: EDUCATION_RANK[lvl]) if levels else None
