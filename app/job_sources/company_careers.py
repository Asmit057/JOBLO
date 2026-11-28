"""Company career pages: reads schema.org JobPosting (JSON-LD) data, only where robots.txt allows it.

It also recognises links to supported ATS boards on a career page, so a company can be switched to
its (much better) public ATS feed.
"""

import hashlib
import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from app.database.models.enums import SourceKind
from app.job_sources.base import (
    CompanyTarget,
    ConnectorError,
    ConnectorResult,
    HttpFetcher,
    JobSourceConnector,
    NormalizedJob,
    SearchCriteria,
)
from app.job_sources.utils import (
    ATS_URL_PATTERNS,
    detect_ats,
    finalize,
    html_to_text,
    map_employment,
    map_workplace,
    parse_date,
    parse_datetime,
)

LD_JSON_RE = re.compile(r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", re.I | re.S)


class RobotsDisallowedError(ConnectorError):
    pass


async def check_robots(fetcher: HttpFetcher, url: str, user_agent: str, cache: dict[str, RobotFileParser]) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConnectorError("Careers URL must be an http(s) URL")
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin not in cache:
        parser = RobotFileParser()
        text = await fetcher.get_text(f"{origin}/robots.txt", allow_404=True)
        parser.parse((text or "").splitlines())
        cache[origin] = parser
    if not cache[origin].can_fetch(user_agent, url):
        raise RobotsDisallowedError(f"robots.txt does not allow fetching {url}")


def _iter_postings(node: Any) -> list[dict]:
    found: list[dict] = []
    if isinstance(node, list):
        for item in node:
            found.extend(_iter_postings(item))
    elif isinstance(node, dict):
        types = node.get("@type")
        types = types if isinstance(types, list) else [types]
        if "JobPosting" in types:
            found.append(node)
        for key in ("@graph", "itemListElement", "item"):
            if key in node:
                found.extend(_iter_postings(node[key]))
    return found


def extract_job_postings(page_html: str) -> list[dict]:
    postings: list[dict] = []
    for block in LD_JSON_RE.findall(page_html):
        try:
            postings.extend(_iter_postings(json.loads(block.strip())))
        except (json.JSONDecodeError, ValueError):
            continue
    return postings


def detect_ats_links(page_html: str) -> list[tuple[str, str]]:
    """All (ats_type, board_token) pairs linked from a page."""
    found: dict[tuple[str, str], None] = {}
    for _, pattern in ATS_URL_PATTERNS:
        for m in pattern.finditer(page_html):
            ats, token = detect_ats(m.group(0))
            if ats and token:
                found[(ats, token)] = None
    return list(found)


def _place(loc: Any) -> str | None:
    if isinstance(loc, list):
        names = [p for p in (_place(x) for x in loc) if p]
        return " / ".join(dict.fromkeys(names)) or None
    if not isinstance(loc, dict):
        return str(loc) if loc else None
    addr = loc.get("address", loc)
    if isinstance(addr, str):
        return addr
    country = addr.get("addressCountry")
    if isinstance(country, dict):
        country = country.get("name")
    parts = [addr.get("addressLocality"), addr.get("addressRegion"), country]
    return ", ".join(str(p) for p in parts if p) or None


class CompanyCareersConnector(JobSourceConnector):
    key = "company_careers"
    display_name = "Company career pages"
    kind = SourceKind.CAREERS_PAGE
    description = "Structured job data (schema.org JobPosting) published on company career pages."
    min_interval_minutes = 120

    def __init__(self, fetcher: HttpFetcher, *, user_agent: str) -> None:
        super().__init__(fetcher)
        self.user_agent = user_agent
        self._robots: dict[str, RobotFileParser] = {}

    def is_configured(self, criteria: SearchCriteria) -> tuple[bool, str | None]:
        if not criteria.companies_for("careers_page"):
            return False, "No tracked companies with a careers page URL"
        return True, None

    async def fetch_jobs(self, criteria: SearchCriteria) -> ConnectorResult:
        result = ConnectorResult()
        companies = criteria.companies_for("careers_page")
        failures = 0
        for company in companies:
            try:
                jobs = await self.fetch_page(company)
            except ConnectorError as exc:
                failures += 1
                result.company_status[company.id] = ("ERROR", 0, str(exc)[:500])
                result.warnings.append(f"{company.name}: {exc}")
                continue
            result.company_status[company.id] = ("OK", len(jobs), None)
            result.jobs.extend(jobs)
        if companies and failures == len(companies):
            raise ConnectorError("All career pages failed: " + "; ".join(result.warnings[:3]))
        result.requests = self.fetcher.requests
        return result

    async def fetch_page(self, company: CompanyTarget) -> list[NormalizedJob]:
        url = company.careers_url or ""
        await check_robots(self.fetcher, url, self.user_agent, self._robots)
        page = await self.fetcher.get_text(url)
        return [self.normalize(p, company, url) for p in extract_job_postings(page or "") if p.get("title")]

    def normalize(self, p: dict, company: CompanyTarget, page_url: str) -> NormalizedJob:
        org = p.get("hiringOrganization")
        org_name = org.get("name") if isinstance(org, dict) else org
        url = urljoin(page_url, str(p.get("url") or page_url))
        identifier = p.get("identifier")
        if isinstance(identifier, dict):
            identifier = identifier.get("value")
        ext = str(identifier) if identifier else hashlib.sha1(f"{url}|{p.get('title')}".encode()).hexdigest()
        remote = str(p.get("jobLocationType") or "").upper() == "TELECOMMUTE"
        location = _place(p.get("jobLocation")) or (_place(p.get("applicantLocationRequirements")) if remote else None)
        employment = p.get("employmentType")
        employment = employment[0] if isinstance(employment, list) and employment else employment
        salary = p.get("baseSalary") if isinstance(p.get("baseSalary"), dict) else {}
        value = salary.get("value") if isinstance(salary.get("value"), dict) else {}
        unit = str(value.get("unitText") or "").upper()

        def _num(v: Any) -> int | None:
            try:
                return int(float(v)) if v not in (None, "") else None
            except (TypeError, ValueError):
                return None

        return finalize(NormalizedJob(
            source_key=self.key,
            external_id=f"{urlparse(page_url).netloc}:{ext}"[:255],
            title=html_to_text(str(p["title"])),
            company_name=str(org_name or company.name),
            description=html_to_text(str(p.get("description") or "")),
            location=location,
            is_remote=remote,
            workplace_type=map_workplace("remote" if remote else None, location=location, is_remote=remote),
            employment_type=map_employment(str(employment) if employment else None),
            salary_min=_num(value.get("minValue") or value.get("value")), salary_max=_num(value.get("maxValue")),
            salary_currency=(salary.get("currency") or None), salary_period=unit if unit in ("YEAR", "MONTH", "HOUR")
            else None,
            posted_at=parse_datetime(p.get("datePosted")),
            application_deadline=parse_date(p.get("validThrough")),
            original_url=url,
            apply_url=url,
            ats_type="careers_page",
            ats_board=urlparse(page_url).netloc,
        ))
