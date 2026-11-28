"""Foundit (formerly Monster India) jobs from Foundit job-alert emails in your inbox (user-assisted apply only).

Foundit has no public job-seeker API, so this connector never contacts Foundit: it only reads alert
emails you already receive.
"""

import re

from app.job_sources.email_alerts import AlertEmailConnector, AlertPlatform


class FounditAlertsConnector(AlertEmailConnector):
    key = "foundit"
    display_name = "Foundit (job alerts)"
    description = "Foundit jobs found in your Foundit job-alert emails. Apply yourself via the original link."
    platform = AlertPlatform(
        key="foundit",
        name="Foundit",
        sender_domains=("foundit.in", "monsterindia.com"),
        url_pattern=re.compile(r"(?:foundit\.in|monsterindia\.com)/job/[\w-]*?-(\d{6,})", re.I),
        canonical_url="https://www.foundit.in/job/{id}",
    )
