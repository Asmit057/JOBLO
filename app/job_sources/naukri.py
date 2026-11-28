"""Naukri jobs from Naukri job-alert emails in your inbox (user-assisted apply only).

Naukri has no public job-seeker API and its terms prohibit scraping and automated applications, so this
connector never contacts Naukri: it only reads alert emails you already receive.
"""

import re

from app.job_sources.email_alerts import AlertEmailConnector, AlertPlatform


class NaukriAlertsConnector(AlertEmailConnector):
    key = "naukri"
    display_name = "Naukri (job alerts)"
    description = "Naukri jobs found in your Naukri job-alert emails. Apply yourself via the original link."
    platform = AlertPlatform(
        key="naukri",
        name="Naukri",
        sender_domains=("naukri.com",),
        url_pattern=re.compile(r"naukri\.com/job-listings-[\w-]*?-(\d{9,})", re.I),
        canonical_url="https://www.naukri.com/job-listings-{id}",
    )
