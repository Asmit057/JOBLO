"""LinkedIn jobs from LinkedIn job-alert emails in your inbox (user-assisted apply only).

LinkedIn has no public job-seeker API and its terms prohibit scraping and automated applications, so this
connector never contacts LinkedIn: it only reads alert emails you already receive.
"""

import re

from app.job_sources.email_alerts import AlertEmailConnector, AlertPlatform


class LinkedInAlertsConnector(AlertEmailConnector):
    key = "linkedin"
    display_name = "LinkedIn (job alerts)"
    description = "LinkedIn jobs found in your LinkedIn job-alert emails. Apply yourself via the original link."
    platform = AlertPlatform(
        key="linkedin",
        name="LinkedIn",
        sender_domains=("linkedin.com",),
        url_pattern=re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(?:[\w-]*?-)?(\d{6,})", re.I),
        canonical_url="https://www.linkedin.com/jobs/view/{id}/",
    )
