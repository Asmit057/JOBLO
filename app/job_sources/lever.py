"""Lever public Postings API (documented, no auth): api.lever.co/v0/postings/{site}?mode=json"""

from urllib.parse import quote

from app.job_sources.base import BoardConnector, CompanyTarget, NormalizedJob, SearchCriteria
from app.job_sources.utils import finalize, html_to_text, map_employment, map_workplace, parse_datetime

API = "https://api.lever.co/v0/postings/{site}"
_INTERVALS = {"per-year-salary": "YEAR", "per-month-salary": "MONTH", "per-hour-wage": "HOUR"}


class LeverConnector(BoardConnector):
    key = "lever"
    ats_type = "lever"
    display_name = "Lever"
    description = "Public job boards of companies hiring through Lever."

    async def fetch_board(self, company: CompanyTarget, criteria: SearchCriteria) -> list[NormalizedJob] | None:
        data = await self.fetcher.get_json(API.format(site=quote(company.board_token or "", safe="")),
                                           params={"mode": "json"}, allow_404=True)
        if data is None:
            return None
        if not isinstance(data, list):  # Lever answers {"ok": false, ...} for unknown sites
            return None
        return self.normalize_all([j for j in data if j.get("id") and j.get("text")], company, self.normalize)

    def normalize(self, j: dict, company: CompanyTarget) -> NormalizedJob:
        cats = j.get("categories") or {}
        locations = cats.get("allLocations") or ([cats["location"]] if cats.get("location") else [])
        location = " / ".join(locations) or None
        if j.get("country") and location and j["country"].upper() == "IN" and "india" not in location.lower():
            location = f"{location}, India"
        parts = [j.get("descriptionPlain") or html_to_text(j.get("description"))]
        for block in j.get("lists") or []:
            parts.append(f"{block.get('text', '')}\n{html_to_text(block.get('content'))}")
        parts.append(j.get("additionalPlain") or html_to_text(j.get("additional")))
        salary = j.get("salaryRange") or {}
        url = j.get("hostedUrl") or f"https://jobs.lever.co/{company.board_token}/{j['id']}"
        return finalize(NormalizedJob(
            source_key=self.key,
            external_id=f"{company.board_token}:{j['id']}",
            title=j["text"],
            company_name=company.name,
            department=cats.get("team") or cats.get("department"),
            description="\n\n".join(p for p in parts if p).strip(),
            location=location,
            workplace_type=map_workplace(j.get("workplaceType"), location=location),
            employment_type=map_employment(cats.get("commitment")),
            salary_min=salary.get("min"), salary_max=salary.get("max"),
            salary_currency=salary.get("currency"), salary_period=_INTERVALS.get(salary.get("interval") or ""),
            posted_at=parse_datetime(j.get("createdAt")),
            original_url=url,
            apply_url=j.get("applyUrl") or url,
            ats_type="lever",
            ats_board=company.board_token,
        ))
