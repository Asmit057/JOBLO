"""Ashby public Job Posting API (documented, no auth): api.ashbyhq.com/posting-api/job-board/{name}"""

from urllib.parse import quote

from app.database.models.enums import EmploymentType
from app.job_sources.base import BoardConnector, CompanyTarget, NormalizedJob, SearchCriteria
from app.job_sources.utils import finalize, html_to_text, map_workplace, parse_datetime

API = "https://api.ashbyhq.com/posting-api/job-board/{name}"
_EMPLOYMENT = {"FullTime": EmploymentType.FULL_TIME, "PartTime": EmploymentType.PART_TIME,
               "Intern": EmploymentType.INTERNSHIP, "Contract": EmploymentType.CONTRACT,
               "Temporary": EmploymentType.CONTRACT}


class AshbyConnector(BoardConnector):
    key = "ashby"
    ats_type = "ashby"
    display_name = "Ashby"
    description = "Public job boards of companies hiring through Ashby."

    async def fetch_board(self, company: CompanyTarget, criteria: SearchCriteria) -> list[NormalizedJob] | None:
        data = await self.fetcher.get_json(API.format(name=quote(company.board_token or "", safe="")),
                                           params={"includeCompensation": "true"}, allow_404=True)
        if data is None:
            return None
        jobs = [j for j in data.get("jobs", []) if j.get("id") and j.get("title") and j.get("isListed", True)]
        return self.normalize_all(jobs, company, self.normalize)

    @staticmethod
    def _salary(j: dict) -> tuple[int | None, int | None, str | None, str | None]:
        for comp in (j.get("compensation") or {}).get("summaryComponents") or []:
            if comp.get("compensationType") == "Salary":
                interval = (comp.get("interval") or "").upper()
                period = "YEAR" if "YEAR" in interval else "MONTH" if "MONTH" in interval else \
                    "HOUR" if "HOUR" in interval else None
                lo, hi = comp.get("minValue"), comp.get("maxValue")
                return (int(lo) if lo else None, int(hi) if hi else None, comp.get("currencyCode"), period)
        return None, None, None, None

    def normalize(self, j: dict, company: CompanyTarget) -> NormalizedJob:
        locations = [j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []]
        location = " / ".join(dict.fromkeys(loc for loc in locations if loc)) or None
        lo, hi, cur, period = self._salary(j)
        url = j.get("jobUrl") or f"https://jobs.ashbyhq.com/{company.board_token}/{j['id']}"
        return finalize(NormalizedJob(
            source_key=self.key,
            external_id=f"{company.board_token}:{j['id']}",
            title=j["title"],
            company_name=company.name,
            department=j.get("department") or j.get("team"),
            description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")),
            location=location,
            is_remote=bool(j.get("isRemote")) and (j.get("workplaceType") in (None, "Remote")),
            workplace_type=map_workplace(j.get("workplaceType"), location=location, is_remote=j.get("isRemote")),
            employment_type=_EMPLOYMENT.get(j.get("employmentType") or ""),
            salary_min=lo, salary_max=hi, salary_currency=cur, salary_period=period,
            posted_at=parse_datetime(j.get("publishedAt")),
            original_url=url,
            apply_url=j.get("applyUrl") or url,
            ats_type="ashby",
            ats_board=company.board_token,
        ))
