"""Official job-search APIs and public feeds: Adzuna, Jooble, Remotive, Arbeitnow."""

from typing import ClassVar

from app.database.models.enums import SourceKind
from app.job_sources.base import (
    ConnectorResult,
    JobSourceConnector,
    NormalizedJob,
    SearchCriteria,
)
from app.job_sources.utils import finalize, html_to_text, map_employment, parse_datetime

# ISO code -> Adzuna country endpoint, and the currency Adzuna reports salaries in.
ADZUNA_COUNTRY_CODES = {"IN": "in", "US": "us", "GB": "gb", "DE": "de", "FR": "fr", "NL": "nl", "CA": "ca",
                        "AU": "au", "SG": "sg", "IT": "it", "ES": "es", "PL": "pl", "AT": "at", "BE": "be",
                        "CH": "ch", "NZ": "nz", "BR": "br", "MX": "mx", "ZA": "za"}
ADZUNA_CURRENCY = {"in": "INR", "us": "USD", "gb": "GBP", "de": "EUR", "fr": "EUR", "nl": "EUR", "ca": "CAD",
                   "au": "AUD", "sg": "SGD", "it": "EUR", "es": "EUR", "pl": "PLN", "at": "EUR", "be": "EUR",
                   "ch": "CHF", "nz": "NZD", "br": "BRL", "mx": "MXN", "za": "ZAR"}


class _SearchConnector(JobSourceConnector):
    kind = SourceKind.AGGREGATOR_API
    needs_terms: ClassVar[bool] = True

    def is_configured(self, criteria: SearchCriteria) -> tuple[bool, str | None]:
        if self.needs_terms and not criteria.search_terms():
            return False, "Add desired job titles or keywords in Job Preferences"
        return True, None


class AdzunaConnector(_SearchConnector):
    """Adzuna Jobs API (free key: developer.adzuna.com). India by default."""

    key = "adzuna"
    display_name = "Adzuna"
    description = "Adzuna job search API (aggregates many Indian job sites). Needs a free API key."
    min_interval_minutes = 60
    API = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"

    def __init__(self, fetcher, *, app_id: str | None, app_key: str | None, country: str = "in") -> None:  # noqa: ANN001
        super().__init__(fetcher)
        self.app_id, self.app_key, self.country = app_id, app_key, country.lower()

    def _searches(self, criteria: SearchCriteria) -> list[tuple[str, bool]]:
        """(country, remote_only) pairs: the home market, plus remote searches in accepted remote countries."""
        markets = {m.upper() for m in criteria.markets}
        pairs = [(self.country, False)] if self.country.upper() in markets else []
        for code in criteria.remote_countries:
            c = ADZUNA_COUNTRY_CODES.get(code.upper())
            if c and c != self.country:
                pairs.append((c, True))
        return pairs

    def is_configured(self, criteria: SearchCriteria) -> tuple[bool, str | None]:
        if not (self.app_id and self.app_key):
            return False, "Set ADZUNA_APP_ID and ADZUNA_APP_KEY"
        if not self._searches(criteria):
            return False, "None of your markets or remote countries are covered by Adzuna"
        return super().is_configured(criteria)

    async def fetch_jobs(self, criteria: SearchCriteria) -> ConnectorResult:
        result = ConnectorResult()
        seen: set[str] = set()
        for country, remote_only in self._searches(criteria):
            wheres = [""] if remote_only else (criteria.preferred_locations[:2] or [""])
            for term in criteria.search_terms():
                for where in wheres:
                    params = {"app_id": self.app_id, "app_key": self.app_key, "results_per_page": 50,
                              "what": f"{term} remote" if remote_only else term,
                              "max_days_old": criteria.max_days_old, "content-type": "application/json"}
                    if where:
                        params["where"] = where
                    data = await self.fetcher.get_json(self.API.format(country=country, page=1), params=params)
                    for j in (data or {}).get("results", []):
                        jid = f"{country}:{j.get('id')}" if country != self.country else str(j.get("id") or "")
                        if j.get("id") and jid not in seen:
                            seen.add(jid)
                            result.jobs.append(self.normalize(j, country, jid))
        result.requests = self.fetcher.requests
        return result

    def normalize(self, j: dict, country: str | None = None, jid: str | None = None) -> NormalizedJob:
        country = country or self.country
        contract = j.get("contract_time") or j.get("contract_type")
        lo, hi = j.get("salary_min"), j.get("salary_max")
        title = html_to_text(j.get("title")) or "Untitled role"
        description = html_to_text(j.get("description"))
        location = (j.get("location") or {}).get("display_name")
        remote = "remote" in f"{title} {description} {location or ''}".lower()
        return finalize(NormalizedJob(
            source_key=self.key, external_id=jid or str(j["id"]),
            title=title,
            company_name=(j.get("company") or {}).get("display_name") or "Unknown company",
            description=description,
            location=f"Remote, {location}" if remote and location and "remote" not in location.lower() else location,
            is_remote=remote,
            employment_type=map_employment(contract),
            salary_min=int(lo) if lo else None, salary_max=int(hi) if hi else None,
            salary_currency=ADZUNA_CURRENCY.get(country) if (lo or hi) else None,
            salary_period="YEAR" if (lo or hi) else None,
            posted_at=parse_datetime(j.get("created")),
            original_url=j.get("redirect_url") or "https://www.adzuna.com/",
        ))


class JoobleConnector(_SearchConnector):
    """Jooble REST API (free key: jooble.org/api/about)."""

    key = "jooble"
    display_name = "Jooble"
    description = "Jooble job search API. Needs a free API key."
    min_interval_minutes = 60
    API = "https://jooble.org/api/{key}"

    def __init__(self, fetcher, *, api_key: str | None) -> None:  # noqa: ANN001
        super().__init__(fetcher)
        self.api_key = api_key

    def is_configured(self, criteria: SearchCriteria) -> tuple[bool, str | None]:
        if not self.api_key:
            return False, "Set JOOBLE_API_KEY"
        return super().is_configured(criteria)

    async def fetch_jobs(self, criteria: SearchCriteria) -> ConnectorResult:
        result = ConnectorResult()
        locations = criteria.preferred_locations[:2] or (["India"] if "IN" in criteria.markets else [""])
        if "REMOTE" in criteria.markets:
            locations.append("Remote")
        seen: set[str] = set()
        for term in criteria.search_terms():
            for loc in locations:
                data = await self.fetcher.post_json(self.API.format(key=self.api_key),
                                                    {"keywords": term, "location": loc, "page": "1"})
                for j in (data or {}).get("jobs", []):
                    jid = str(j.get("id") or j.get("link") or "")
                    if jid and jid not in seen and j.get("link"):
                        seen.add(jid)
                        result.jobs.append(self.normalize(j, jid))
        result.requests = self.fetcher.requests
        return result

    def normalize(self, j: dict, jid: str) -> NormalizedJob:
        return finalize(NormalizedJob(
            source_key=self.key, external_id=jid[:255],
            title=html_to_text(j.get("title")) or "Untitled role",
            company_name=j.get("company") or "Unknown company",
            description=html_to_text(j.get("snippet")),
            location=j.get("location") or None,
            employment_type=map_employment(j.get("type")),
            posted_at=parse_datetime(j.get("updated")),
            original_url=j["link"],
        ))


class RemotiveConnector(_SearchConnector):
    """Remotive public remote-jobs API. Their terms: link back, credit Remotive, at most ~4 calls/day."""

    key = "remotive"
    display_name = "Remotive"
    description = "Remote jobs from Remotive (listings link back to Remotive; jobs are delayed 24h)."
    min_interval_minutes = 360
    API = "https://remotive.com/api/remote-jobs"

    def is_configured(self, criteria: SearchCriteria) -> tuple[bool, str | None]:
        if "REMOTE" not in {m.upper() for m in criteria.markets} and not criteria.remote_countries:
            return False, "Add REMOTE to your markets or set remote_countries"
        return super().is_configured(criteria)

    async def fetch_jobs(self, criteria: SearchCriteria) -> ConnectorResult:
        result = ConnectorResult()
        seen: set[str] = set()
        for term in criteria.search_terms(limit=2):
            data = await self.fetcher.get_json(self.API, params={"search": term, "limit": 100})
            for j in (data or {}).get("jobs", []):
                jid = str(j.get("id") or "")
                if jid and jid not in seen and j.get("url"):
                    seen.add(jid)
                    result.jobs.append(self.normalize(j))
        result.requests = self.fetcher.requests
        return result

    def normalize(self, j: dict) -> NormalizedJob:
        region = j.get("candidate_required_location") or "Worldwide"
        return finalize(NormalizedJob(
            source_key=self.key, external_id=str(j["id"]),
            title=j.get("title") or "Untitled role",
            company_name=j.get("company_name") or "Unknown company",
            department=j.get("category"),
            description=html_to_text(j.get("description")),
            location=f"Remote ({region})",
            is_remote=True,
            employment_type=map_employment(j.get("job_type")),
            posted_at=parse_datetime(j.get("publication_date")),
            original_url=j["url"],  # always link back to Remotive
        ))


class ArbeitnowConnector(_SearchConnector):
    """Arbeitnow public job board API (no key). Only remote roles matching your titles are kept."""

    key = "arbeitnow"
    display_name = "Arbeitnow"
    description = "Remote roles from the Arbeitnow job board API."
    min_interval_minutes = 120
    API = "https://www.arbeitnow.com/api/job-board-api"
    PAGES = 2

    def is_configured(self, criteria: SearchCriteria) -> tuple[bool, str | None]:
        if "REMOTE" not in {m.upper() for m in criteria.markets} and not criteria.remote_countries:
            return False, "Add REMOTE to your markets or set remote_countries"
        return super().is_configured(criteria)

    async def fetch_jobs(self, criteria: SearchCriteria) -> ConnectorResult:
        result = ConnectorResult()
        terms = [t.lower() for t in criteria.search_terms(limit=10)]
        for page in range(1, self.PAGES + 1):
            data = await self.fetcher.get_json(self.API, params={"page": page})
            items = (data or {}).get("data", [])
            for j in items:
                title = (j.get("title") or "").lower()
                if j.get("remote") and j.get("slug") and any(all(w in title for w in t.split()) for t in terms):
                    result.jobs.append(self.normalize(j))
            if not items:
                break
        result.requests = self.fetcher.requests
        return result

    def normalize(self, j: dict) -> NormalizedJob:
        types = j.get("job_types") or []
        return finalize(NormalizedJob(
            source_key=self.key, external_id=str(j["slug"])[:255],
            title=j.get("title") or "Untitled role",
            company_name=j.get("company_name") or "Unknown company",
            description=html_to_text(j.get("description")),
            location=f"Remote ({j['location']})" if j.get("location") else "Remote",
            is_remote=True,
            employment_type=map_employment(types[0] if types else None),
            posted_at=parse_datetime(j.get("created_at")),
            original_url=j.get("url") or f"https://www.arbeitnow.com/jobs/{j['slug']}",
        ))
