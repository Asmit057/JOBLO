"""Synthetic API payloads shaped like the real public APIs (checked against live responses on 2026-11-28)."""

GREENHOUSE_GITLAB = {
    "jobs": [
        {
            "id": 111, "title": "Senior Backend Engineer (Python)", "company_name": "GitLab",
            "absolute_url": "https://job-boards.greenhouse.io/gitlab/jobs/111",
            "location": {"name": "Bengaluru, India"},
            "content": "&lt;p&gt;You have 3-5 years of experience with Python, FastAPI and PostgreSQL.&lt;/p&gt;"
                       "&lt;script&gt;alert('x')&lt;/script&gt;&lt;ul&gt;&lt;li&gt;Docker&lt;/li&gt;&lt;/ul&gt;",
            "first_published": "2026-11-20T10:00:00-05:00", "updated_at": "2026-11-25T10:00:00-05:00",
            "departments": [{"name": "Engineering"}], "application_deadline": None,
        },
        {
            "id": 112, "title": "Account Executive", "company_name": "GitLab",
            "absolute_url": "https://job-boards.greenhouse.io/gitlab/jobs/112",
            "location": {"name": "Austin, Texas, United States"}, "content": "Sales role",
            "first_published": "2026-11-20T10:00:00-05:00",
        },
        {
            "id": 113, "title": "Site Reliability Engineer", "company_name": "GitLab",
            "absolute_url": "https://job-boards.greenhouse.io/gitlab/jobs/113",
            "location": {"name": "Remote, APAC"}, "content": "Kubernetes and Terraform at scale.",
            "first_published": "2026-11-22T10:00:00-05:00",
        },
    ]
}

LEVER_CRED = [
    {
        "id": "abc-1", "text": "Backend Engineer",
        "categories": {"commitment": "Full-time", "location": "Bangalore", "team": "Engineering",
                       "allLocations": ["Bangalore"]},
        "country": "IN", "workplaceType": "onsite",
        "descriptionPlain": "Build Python microservices on AWS.",
        "lists": [{"text": "Requirements", "content": "<li>2+ years of experience in backend</li>"}],
        "additionalPlain": "",
        "hostedUrl": "https://jobs.lever.co/cred/abc-1", "applyUrl": "https://jobs.lever.co/cred/abc-1/apply",
        "createdAt": 1795000000000,
        "salaryRange": {"min": 2000000, "max": 3000000, "currency": "INR", "interval": "per-year-salary"},
    }
]

ASHBY_LINEAR = {
    "jobs": [
        {
            "id": "a1", "title": "Product Engineer", "location": "Remote", "secondaryLocations": [],
            "isRemote": True, "workplaceType": "Remote", "employmentType": "FullTime", "isListed": True,
            "publishedAt": "2026-11-21T02:20:02.702+00:00", "jobUrl": "https://jobs.ashbyhq.com/linear/a1",
            "applyUrl": "https://jobs.ashbyhq.com/linear/a1/application", "descriptionPlain": "TypeScript, React.",
            "department": "Engineering",
            "compensation": {"summaryComponents": [{"compensationType": "Salary", "interval": "1 YEAR",
                                                    "currencyCode": "USD", "minValue": 150000, "maxValue": 200000}]},
        },
        {"id": "a2", "title": "Hidden role", "location": "Remote", "isListed": False, "isRemote": True,
         "jobUrl": "https://jobs.ashbyhq.com/linear/a2"},
    ]
}

SMARTRECRUITERS_LIST = {
    "offset": 0, "limit": 100, "totalFound": 2,
    "content": [
        {"id": "7001", "name": "Data Engineer", "releasedDate": "2026-11-20T08:00:00.000Z",
         "location": {"city": "Hyderabad", "region": "Telangana", "country": "in", "remote": False,
                      "fullLocation": "Hyderabad, Telangana, India"},
         "typeOfEmployment": {"label": "Full-time"}, "company": {"name": "Freshworks"},
         "ref": "https://api.smartrecruiters.com/v1/companies/Freshworks/postings/7001"},
        {"id": "7002", "name": "Warehouse Lead", "releasedDate": "2026-11-20T08:00:00.000Z",
         "location": {"city": "Denver", "region": "CO", "country": "us", "remote": False,
                      "fullLocation": "Denver, CO, United States"},
         "ref": "https://api.smartrecruiters.com/v1/companies/Freshworks/postings/7002"},
    ],
}
SMARTRECRUITERS_DETAIL = {
    "postingUrl": "https://jobs.smartrecruiters.com/Freshworks/7001-data-engineer",
    "applyUrl": "https://jobs.smartrecruiters.com/Freshworks/7001-data-engineer?oga=true",
    "jobAd": {"sections": {"jobDescription": {"title": "Job", "text": "<p>Spark, Airflow and SQL.</p>"},
                           "qualifications": {"title": "Q", "text": "<p>4+ years of experience</p>"}}},
}

WORKABLE_HF = {
    "name": "Hugging Face",
    "jobs": [{"title": "ML Engineer", "shortcode": "81B46579FE", "employment_type": "Full-time",
              "telecommuting": True, "url": "https://apply.workable.com/j/81B46579FE",
              "application_url": "https://apply.workable.com/j/81B46579FE/apply", "published_on": "2026-11-19",
              "locations": [{"country": "India", "countryCode": "IN", "city": "Bengaluru", "region": "Karnataka",
                             "hidden": False}],
              "description": "<p>PyTorch and Python.</p>"}],
}

ADZUNA_RESULTS = {
    "count": 2,
    "results": [
        {"id": "5001", "title": "Senior <strong>Backend</strong> Engineer", "company": {"display_name": "GitLab Inc."},
         "location": {"display_name": "Bangalore, Karnataka"}, "description": "Python backend role ...",
         "created": "2026-11-21T00:00:00Z", "redirect_url": "https://www.adzuna.in/land/ad/5001",
         "salary_min": 3000000, "salary_max": 4500000, "contract_time": "full_time"},
        {"id": "5002", "title": "Python Developer", "company": {"display_name": "Initech Pvt Ltd"},
         "location": {"display_name": "Pune, Maharashtra"},
         "description": "Send your CV to careers@initech.example for this Python role.",
         "created": "2026-11-21T00:00:00Z", "redirect_url": "https://www.adzuna.in/land/ad/5002"},
    ],
}

REMOTIVE_JOBS = {
    "jobs": [
        {"id": 9001, "url": "https://remotive.com/remote-jobs/software-dev/python-engineer-9001",
         "title": "Python Engineer", "company_name": "Globex", "category": "Software Development",
         "job_type": "full_time", "publication_date": "2026-11-25T11:26:35",
         "candidate_required_location": "Worldwide", "description": "<p>Django</p>"},
        {"id": 9002, "url": "https://remotive.com/remote-jobs/software-dev/backend-9002",
         "title": "Backend Engineer", "company_name": "Umbrella", "job_type": "full_time",
         "publication_date": "2026-11-25T11:26:35", "candidate_required_location": "USA Only",
         "description": "<p>Go</p>"},
    ]
}

LINKEDIN_ALERT = """
<html><head><style>.x{color:red}</style></head><body><table>
<tr><td><a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trackingId=abc&amp;refId=1">Python Developer</a></td></tr>
<tr><td>Acme Software</td></tr><tr><td>Pune, Maharashtra, India</td></tr>
<tr><td><a href="https://www.linkedin.com/comm/jobs/view/4012345678/">View job</a></td></tr>
<tr><td><a href="https://www.linkedin.com/comm/jobs/view/4099999999/">Data Engineer</a></td></tr>
<tr><td>Globex</td></tr><tr><td>Remote</td></tr>
<tr><td><a href="https://www.linkedin.com/comm/jobs/search?keywords=python">See all jobs</a></td></tr>
<tr><td><a href="https://www.linkedin.com/comm/jobs/view/4055555555/">Sales Manager</a></td></tr>
<tr><td>Hooli</td></tr><tr><td>New York, United States</td></tr>
</table></body></html>
"""

NAUKRI_ALERT = """
<div><a href="https://www.naukri.com/job-listings-backend-developer-initech-bengaluru-3-to-6-years-201124012345?src=alert">
Backend Developer</a><span>Initech</span><span>Bengaluru</span></div>
"""

INDEED_ALERT = """
<p><a href="https://click.indeed.com/?url=https%3A%2F%2Fin.indeed.com%2Frc%2Fclk%3Fjk%3Dabc123def4567890%26from%3Dja">
Java Developer</a></p><p>Vandelay Industries</p><p>Hyderabad, Telangana</p>
"""

CAREERS_PAGE = """
<html><head>
<script type="application/ld+json">
{"@context": "https://schema.org", "@graph": [{"@type": "Organization", "name": "Initrode"},
 {"@type": "JobPosting", "title": "Platform Engineer", "identifier": {"@type": "PropertyValue", "value": "PE-7"},
  "hiringOrganization": {"@type": "Organization", "name": "Initrode"},
  "jobLocation": {"@type": "Place", "address": {"addressLocality": "Chennai", "addressCountry": "IN"}},
  "employmentType": "FULL_TIME", "datePosted": "2026-11-18", "validThrough": "2026-12-31",
  "description": "<p>Kubernetes, Go and Terraform.</p>", "url": "/careers/pe-7"}]}
</script></head><body><a href="https://boards.greenhouse.io/initrode">Open roles</a></body></html>
"""
