"""Workable public jobs widget API (no auth): apply.workable.com/api/v1/widget/accounts/{subdomain}?details=true"""

from urllib.parse import quote

from app.job_sources.base import BoardConnector, CompanyTarget, NormalizedJob, SearchCriteria
from app.job_sources.utils import finalize, html_to_text, map_employment, map_workplace, parse_datetime

API = "https://apply.workable.com/api/v1/widget/accounts/{account}"


class WorkableConnector(BoardConnector):
    key = "workable"
    ats_type = "workable"
    display_name = "Workable"
    description = "Public job boards of companies hiring through Workable."

    async def fetch_board(self, company: CompanyTarget, criteria: SearchCriteria) -> list[NormalizedJob] | None:
        data = await self.fetcher.get_json(API.format(account=quote(company.board_token or "", safe="")),
                                           params={"details": "true"}, allow_404=True)
        if data is None:
            return None
        jobs = [j for j in data.get("jobs", []) if j.get("shortcode") and j.get("title")]
        return self.normalize_all(jobs, company, self.normalize)

    def normalize(self, j: dict, company: CompanyTarget) -> NormalizedJob:
        locs = j.get("locations") or [{"city": j.get("city"), "region": j.get("state"), "country": j.get("country")}]
        names = []
        for loc in locs:
            if loc.get("hidden"):
                continue
            names.append(", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x))
        location = " / ".join(dict.fromkeys(n for n in names if n)) or None
        url = j.get("url") or f"https://apply.workable.com/j/{j['shortcode']}"
        remote = bool(j.get("telecommuting"))
        return finalize(NormalizedJob(
            source_key=self.key,
            external_id=f"{company.board_token}:{j['shortcode']}",
            title=j["title"],
            company_name=company.name,
            department=j.get("department") or None,
            description=html_to_text(j.get("description")),
            location=location,
            is_remote=remote,
            workplace_type=map_workplace("remote" if remote else None, location=location, is_remote=remote),
            employment_type=map_employment(j.get("employment_type")),
            posted_at=parse_datetime(j.get("published_on") or j.get("created_at")),
            original_url=url,
            apply_url=j.get("application_url") or url,
            ats_type="workable",
            ats_board=company.board_token,
        ))
