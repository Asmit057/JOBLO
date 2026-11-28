"""Indeed jobs from Indeed job-alert emails in your inbox (user-assisted apply only).

Indeed's job-search API is not open to job seekers and its terms prohibit scraping and automated
applications, so this connector never contacts Indeed: it only reads alert emails you already receive.
"""

import re

from app.job_sources.email_alerts import AlertEmailConnector, AlertPlatform


class IndeedAlertsConnector(AlertEmailConnector):
    key = "indeed"
    display_name = "Indeed (job alerts)"
    description = "Indeed jobs found in your Indeed job-alert emails. Apply yourself via the original link."
    platform = AlertPlatform(
        key="indeed",
        name="Indeed",
        sender_domains=("indeed.com", "indeed.co.in"),
        url_pattern=re.compile(
            r"indeed\.(?:com|co\.in)/(?:viewjob|rc/clk|pagead/clk|m/viewjob)\?(?:[^\"'\s]*?&)?jk=([0-9a-f]{12,20})",
            re.I,
        ),
        canonical_url="https://in.indeed.com/viewjob?jk={id}",
    )
