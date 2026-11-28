"""Job-alert emails: discover LinkedIn/Naukri/Indeed/Foundit jobs from alerts already in the user's inbox.

These platforms have no public job-seeker API and their terms forbid scraping and automated
applications. So we never visit their sites automatically: we only read the alert emails the user
already receives (read-only IMAP), and every job found this way is marked for user-assisted applying.
"""

import asyncio
import email
import imaplib
import re
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import Message
from html.parser import HTMLParser
from typing import ClassVar

from app.database.models.enums import ApplyChannel, SourceKind
from app.job_sources.base import (
    ConnectorError,
    ConnectorResult,
    EmailAccess,
    JobSourceConnector,
    NormalizedJob,
    SearchCriteria,
)
from app.job_sources.utils import finalize, unwrap_redirect

MAX_MESSAGES = 50
GENERIC_LINK_TEXT = {
    "view job", "view", "apply", "apply now", "easy apply", "view details", "see all jobs", "view all jobs",
    "see more jobs", "view more", "unsubscribe", "manage alerts", "save", "learn more", "see job",
    "view similar jobs", "", "more jobs",
}


# ---------------------------------------------------------------- IMAP (read-only)
def _imap_fetch(access: EmailAccess, sender_domains: tuple[str, ...], since: datetime) -> list[str]:
    context = ssl.create_default_context()
    try:
        conn = imaplib.IMAP4_SSL(access.host, access.port, ssl_context=context, timeout=30)
    except (OSError, imaplib.IMAP4.error) as exc:
        raise ConnectorError(f"Could not connect to {access.host}: {type(exc).__name__}") from exc
    try:
        try:
            conn.login(access.username, access.password)
        except imaplib.IMAP4.error as exc:
            raise ConnectorError("Email login failed (for Gmail use an App Password)") from exc
        status, _ = conn.select(f'"{access.folder}"', readonly=True)  # read-only: never marks mail as read
        if status != "OK":
            raise ConnectorError(f"Mailbox folder '{access.folder}' not found")
        since_str = since.strftime("%d-%b-%Y")
        ids: list[bytes] = []
        for domain in sender_domains:
            status, data = conn.search(None, "SINCE", since_str, "FROM", f'"{domain}"')
            if status == "OK" and data and data[0]:
                ids.extend(data[0].split())
        bodies: list[str] = []
        for msg_id in sorted(set(ids), key=int, reverse=True)[:MAX_MESSAGES]:
            status, data = conn.fetch(msg_id, "(BODY.PEEK[])")
            if status == "OK" and data and isinstance(data[0], tuple):
                bodies.append(_message_html(email.message_from_bytes(data[0][1])))
        return bodies
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass


def _message_html(msg: Message) -> str:
    html_part, text_part = None, None
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ctype = part.get_content_type()
        if ctype not in ("text/html", "text/plain") or part.get_filename():
            continue
        payload = part.get_payload(decode=True) or b""
        text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        if ctype == "text/html" and html_part is None:
            html_part = text
        elif ctype == "text/plain" and text_part is None:
            text_part = text
    if html_part:
        return html_part
    # Plain-text alert: turn bare URLs into anchors so the same parser works.
    return re.sub(r"(https?://\S+)", r'<a href="\1">\1</a>', text_part or "")


async def fetch_alert_emails(access: EmailAccess, sender_domains: tuple[str, ...]) -> list[str]:
    since = datetime.now(UTC) - timedelta(days=access.lookback_days)
    return await asyncio.to_thread(_imap_fetch, access, sender_domains, since)


def verify_imap_login(access: EmailAccess) -> None:
    """Raise ConnectorError if the mailbox can't be opened read-only."""
    _imap_fetch(access, (), datetime.now(UTC))


# ---------------------------------------------------------------- alert HTML parsing
class _AlertTokenizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tokens: list[tuple[str, str, str]] = []  # (kind, href, text)
        self._href: str | None = None
        self._text: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        if tag in ("style", "script", "head", "title"):
            self._skip += 1
        if tag == "a":
            self._href = dict(attrs).get("href") or ""
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script", "head", "title"):
            self._skip = max(0, self._skip - 1)
        if tag == "a" and self._href is not None:
            self.tokens.append(("a", self._href, " ".join("".join(self._text).split())))
            self._href = None

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._href is not None:
            self._text.append(data)
        elif data.strip():
            self.tokens.append(("text", "", " ".join(data.split())))


@dataclass
class AlertPlatform:
    key: str
    name: str
    sender_domains: tuple[str, ...]
    url_pattern: re.Pattern[str]
    canonical_url: str  # format string with {id}


def parse_alert_html(page_html: str, platform: AlertPlatform, source_key: str) -> list[NormalizedJob]:
    tokenizer = _AlertTokenizer()
    try:
        tokenizer.feed(page_html)
    except Exception:  # noqa: BLE001
        return []
    tokens = tokenizer.tokens

    cards: dict[str, dict[str, object]] = {}
    order: list[str] = []
    current: str | None = None
    for kind, href, text in tokens:
        if kind == "a":
            target = unwrap_redirect(href)
            m = platform.url_pattern.search(target) or platform.url_pattern.search(href)
            if m:
                job_id = m.group(1)
                current = job_id
                card = cards.setdefault(job_id, {"title": None, "after": []})
                if job_id not in order:
                    order.append(job_id)
                if card["title"] is None and text.lower() not in GENERIC_LINK_TEXT and len(text) > 2:
                    card["title"] = text
                continue
            current = None if text.lower() in GENERIC_LINK_TEXT else current
        elif current is not None:
            after = cards[current]["after"]
            assert isinstance(after, list)
            if len(after) < 4 and len(text) <= 120:
                after.append(text)

    jobs: list[NormalizedJob] = []
    for job_id in order:
        card = cards[job_id]
        title = card["title"]
        if not title:
            continue
        after = [t for t in card["after"] if isinstance(t, str) and t.lower() not in GENERIC_LINK_TEXT]  # type: ignore[union-attr]
        company = after[0] if after else "Unknown company"
        location = after[1] if len(after) > 1 else None
        url = platform.canonical_url.format(id=job_id)
        jobs.append(finalize(NormalizedJob(
            source_key=source_key, external_id=job_id[:255], title=str(title), company_name=company,
            description=" · ".join(after), location=location, original_url=url, apply_url=url,
        )))
    for job in jobs:  # always user-assisted for these platforms
        job.apply_channel, job.apply_email, job.ats_type, job.ats_board = ApplyChannel.ASSIST, None, None, None
    return jobs


class AlertEmailConnector(JobSourceConnector):
    kind = SourceKind.EMAIL_ALERTS
    auto_apply_supported = False
    min_interval_minutes = 30
    platform: ClassVar[AlertPlatform]

    def is_configured(self, criteria: SearchCriteria) -> tuple[bool, str | None]:
        if criteria.email is None:
            return False, "Connect your email (read-only) to read job-alert emails"
        return True, None

    async def fetch_jobs(self, criteria: SearchCriteria) -> ConnectorResult:
        assert criteria.email is not None
        result = ConnectorResult()
        seen: set[str] = set()
        for body in await fetch_alert_emails(criteria.email, self.platform.sender_domains):
            for job in parse_alert_html(body, self.platform, self.key):
                if job.external_id not in seen:
                    seen.add(job.external_id)
                    result.jobs.append(job)
        return result
