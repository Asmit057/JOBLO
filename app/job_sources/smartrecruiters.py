"""SmartRecruiters public Posting API (documented, no auth): api.smartrecruiters.com/v1/companies/{id}/postings

The listing has no descriptions, so details are fetched only for postings in the user's markets, capped per run.
"""

from urllib.parse import quote

from app.job_sources.base import BoardConnector, CompanyTarget, NormalizedJob, SearchCriteria
from app.job_sources.location import location_matches
from app.job_sources.utils import finalize, html_to_text, map_employment, map_workplace, parse_datetime

API = "https://api.smartrecruiters.com/v1/companies/{company}/postings"
PAGE = 100
MAX_PAGES = 10


class SmartRecruitersConnector(BoardConnector):
    key = "smartrecruiters"
    ats_type = "smartrecruiters"
    display_name = "SmartRecruiters"
    description = "Public job boards of companies hiring through SmartRecruiters."

    def __init__(self, fetcher, *, max_detail_fetches: int = 40) -> None:  # noqa: ANN001
        super().__init__(fetcher)
        self.max_detail_fetches = max_detail_fetches

    async def fetch_board(self, company: CompanyTarget, criteria: SearchCriteria) -> list[NormalizedJob] | None:
        base = API.format(company=quote(company.board_token or "", safe=""))
        postings: list[dict] = []
        for page in range(MAX_PAGES):
            data = await self.fetcher.get_json(base, params={"limit": PAGE, "offset": page * PAGE}, allow_404=True)
            if data is None:
                return None
            content = data.get("content") or []
            postings.extend(content)
            if len(content) < PAGE or len(postings) >= int(data.get("totalFound") or 0):
                break
        # Note: SmartRecruiters answers 200 with an empty list for unknown company ids too.

        jobs: list[NormalizedJob] = []
        details_left = self.max_detail_fetches
        for p in postings:
            try:
                job = self.normalize(p, company)
            except Exception:  # noqa: BLE001 - skip a malformed posting
                self.skipped += 1
                continue
            if not location_matches(job.location, job.is_remote, criteria.markets, criteria.remote_countries):
                continue  # not in the user's markets: skip the detail request entirely
            if details_left > 0 and p.get("ref"):
                details_left -= 1
                detail = await self.fetcher.get_json(p["ref"], allow_404=True)
                if detail:
                    sections = (detail.get("jobAd") or {}).get("sections") or {}
                    job.description = "\n\n".join(
                        html_to_text(s.get("text")) for s in sections.values() if isinstance(s, dict) and s.get("text")
                    )
                    job.original_url = detail.get("postingUrl") or job.original_url
                    job.apply_url = detail.get("applyUrl") or job.apply_url
                    job = finalize(job)
            jobs.append(job)
        return jobs

    def normalize(self, p: dict, company: CompanyTarget) -> NormalizedJob:
        loc = p.get("location") or {}
        parts = [loc.get("city"), loc.get("region")]
        country = (loc.get("country") or "").upper()
        location = loc.get("fullLocation") or ", ".join(x for x in parts if x) or None
        if country == "IN" and location and "india" not in location.lower():
            location = f"{location}, India"
        url = f"https://jobs.smartrecruiters.com/{company.board_token}/{p['id']}"
        workplace = "remote" if loc.get("remote") else "hybrid" if loc.get("hybrid") else None
        return finalize(NormalizedJob(
            source_key=self.key,
            external_id=f"{company.board_token}:{p['id']}",
            title=p.get("name") or "Untitled role",
            company_name=(p.get("company") or {}).get("name") or company.name,
            department=(p.get("department") or {}).get("label"),
            location=location,
            is_remote=bool(loc.get("remote")),
            workplace_type=map_workplace(workplace, location=location, is_remote=loc.get("remote")),
            employment_type=map_employment((p.get("typeOfEmployment") or {}).get("label")),
            posted_at=parse_datetime(p.get("releasedDate")),
            original_url=url,
            apply_url=url,
            ats_type="smartrecruiters",
            ats_board=company.board_token,
        ))
