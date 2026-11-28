"""Read company replies in your inbox (read-only) and SUGGEST status updates for your applications.

Emails are untrusted: we only pattern-match them, never follow their instructions, and never change a status
on our own. A suggestion waits until you accept it.
"""

import asyncio
import email
import imaplib
import re
import ssl
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.header import decode_header, make_header
from email.message import Message
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import EmailIntegration, NotificationType, UserJobSettings
from app.database.models.applications import Application, ApplicationStatus
from app.job_sources.base import ConnectorError, EmailAccess
from app.job_sources.utils import html_to_text
from app.jobs.dedup import normalize_company
from app.notifications.service import notify

MAX_MESSAGES = 200
TRACKED = (ApplicationStatus.APPLIED, ApplicationStatus.NEEDS_REVIEW, ApplicationStatus.SHORTLISTED,
           ApplicationStatus.INTERVIEW_SCHEDULED)
# Most specific first.
RULES: list[tuple[ApplicationStatus, re.Pattern[str]]] = [
    (ApplicationStatus.OFFER_RECEIVED, re.compile(r"\b(offer letter|pleased to offer|extend (you )?an offer|"
                                                  r"job offer)\b", re.I)),
    (ApplicationStatus.INTERVIEW_SCHEDULED, re.compile(r"\b(interview (invitation|invite|scheduled|confirmation)|"
                                                       r"invite you to (an |a )?interview|schedule (an |a )?"
                                                       r"(interview|call|chat)|your availability for (an |a )?"
                                                       r"(interview|call))\b", re.I)),
    (ApplicationStatus.REJECTED, re.compile(r"(unfortunately|we regret|not (be )?moving forward|decided to (move|"
                                            r"proceed) (forward )?with other candidates|will not be progressing|"
                                            r"position has been filled|not been selected)", re.I)),
    (ApplicationStatus.SHORTLISTED, re.compile(r"\b(shortlisted|next steps? in (the|our) process|"
                                               r"(take-home|technical|online) (assessment|assignment|test)|"
                                               r"move(d)? (you )?forward to the next)\b", re.I)),
    (ApplicationStatus.APPLIED, re.compile(r"(thank(s| you) for (applying|your application)|"
                                           r"(we('ve| have) )?received your application|application (was |has been )?"
                                           r"(received|submitted))", re.I)),
]
RANK = {ApplicationStatus.NEEDS_REVIEW: 0, ApplicationStatus.APPLIED: 1, ApplicationStatus.SHORTLISTED: 2,
        ApplicationStatus.INTERVIEW_SCHEDULED: 3, ApplicationStatus.REJECTED: 4, ApplicationStatus.OFFER_RECEIVED: 5}


@dataclass
class InboxMessage:
    message_id: str
    sender: str
    subject: str
    date: datetime | None
    text: str


def _decode(value: str | None) -> str:
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:  # noqa: BLE001
        return value or ""


def _text(msg: Message) -> str:
    plain, html = None, None
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_filename():
            continue
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        body = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        if part.get_content_type() == "text/plain" and plain is None:
            plain = body
        elif part.get_content_type() == "text/html" and html is None:
            html = body
    return (plain or html_to_text(html) or "")[:20_000]


def _imap_recent(access: EmailAccess, since: datetime) -> list[InboxMessage]:
    try:
        conn = imaplib.IMAP4_SSL(access.host, access.port, ssl_context=ssl.create_default_context(), timeout=30)
    except (OSError, imaplib.IMAP4.error) as exc:
        raise ConnectorError(f"Could not connect to {access.host}") from exc
    try:
        try:
            conn.login(access.username, access.password)
        except imaplib.IMAP4.error as exc:
            raise ConnectorError("Email login failed") from exc
        if conn.select(f'"{access.folder}"', readonly=True)[0] != "OK":  # read-only: never marks mail as read
            raise ConnectorError(f"Folder '{access.folder}' not found")
        status, data = conn.search(None, "SINCE", since.strftime("%d-%b-%Y"))
        ids = data[0].split() if status == "OK" and data and data[0] else []
        out: list[InboxMessage] = []
        for msg_id in sorted(ids, key=int, reverse=True)[:MAX_MESSAGES]:
            status, parts = conn.fetch(msg_id, "(BODY.PEEK[])")
            if status != "OK" or not parts or not isinstance(parts[0], tuple):
                continue
            msg = email.message_from_bytes(parts[0][1])
            try:
                date = email.utils.parsedate_to_datetime(msg.get("Date")) if msg.get("Date") else None
            except (TypeError, ValueError):
                date = None
            out.append(InboxMessage(message_id=msg.get("Message-ID", msg_id.decode()), sender=_decode(msg.get("From")),
                                    subject=_decode(msg.get("Subject")), date=date, text=_text(msg)))
        return out
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass


async def fetch_recent_messages(access: EmailAccess, since: datetime) -> list[InboxMessage]:
    return await asyncio.to_thread(_imap_recent, access, since)


def classify(text: str) -> tuple[ApplicationStatus, str] | None:
    for status, pattern in RULES:
        if m := pattern.search(text):
            start = max(0, m.start() - 100)
            return status, text[start: m.end() + 150].replace("\n", " ").strip()
    return None


def _mentions(company: str, haystack: str) -> bool:
    key = normalize_company(company)
    return bool(key) and re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", haystack.lower()) is not None


async def scan_inbox(db: AsyncSession, user_id: uuid.UUID, *, fetcher: Any = None) -> dict[str, Any]:
    """Match recent emails to your applications and record suggested statuses (you accept or dismiss them)."""
    settings_row = await db.scalar(select(UserJobSettings).where(UserJobSettings.user_id == user_id))
    if settings_row and not (settings_row.notification_settings or {}).get("inbox_tracking_enabled", True):
        return {"status": "DISABLED", "suggestions": 0}
    integ = await db.scalar(select(EmailIntegration).where(EmailIntegration.user_id == user_id,
                                                           EmailIntegration.enabled.is_(True)))
    if integ is None:
        return {"status": "NOT_CONFIGURED", "suggestions": 0}
    apps = (await db.scalars(select(Application).where(
        Application.user_id == user_id, Application.status.in_(TRACKED), Application.submitted_at.is_not(None),
        Application.submitted_at >= datetime.now(UTC) - timedelta(days=90)))).all()
    if not apps:
        return {"status": "OK", "messages": 0, "suggestions": 0}
    earliest = min(a.submitted_at for a in apps if a.submitted_at) - timedelta(days=1)
    access = EmailAccess(host=integ.imap_host, port=integ.imap_port, username=integ.username,
                         password=integ.password, folder=integ.folder)
    try:
        messages = await (fetcher or fetch_recent_messages)(access, earliest)
    except ConnectorError as exc:
        return {"status": "FAILED", "error": str(exc), "suggestions": 0}

    # All your applications (any status) at these companies, to tell which role an email is about.
    everything = (await db.scalars(select(Application).where(Application.user_id == user_id))).all()
    tracked_ids = {a.id for a in apps}

    suggestions = 0
    for msg in messages:
        haystack = f"{msg.sender}\n{msg.subject}\n{msg.text[:3000]}"
        low = haystack.lower()
        at_company = [a for a in everything if _mentions(a.company_name, haystack)]
        if not at_company:
            continue
        titled = [a for a in at_company if a.job_title.lower() in low]
        if titled:
            # The email names a role: it is about that application only (skip if it isn't being tracked).
            target = max(titled, key=lambda a: len(a.job_title))
            if target.id not in tracked_ids:
                continue
        else:
            open_ones = [a for a in at_company if a.id in tracked_ids]
            if len(open_ones) != 1:
                continue  # ambiguous: several open applications at this company and no role named
            target = open_ones[0]
        app = next(a for a in apps if a.id == target.id)
        found = classify(f"{msg.subject}\n{msg.text}")
        if found is None:
            continue
        status, snippet = found
        current = ApplicationStatus(app.status)
        moves_forward = RANK.get(status, 0) > RANK.get(current, 0)
        if status == current or not (moves_forward or status == ApplicationStatus.REJECTED):
            continue  # nothing new: we only suggest moving forward, or a rejection
        reason = f'"{msg.subject[:120]}" from {msg.sender[:80]}: {snippet[:300]}'
        app.suggested_status, app.suggestion_reason, app.suggestion_at = status.value, reason[:1000], datetime.now(UTC)
        note = await notify(db, user_id, NotificationType.STATUS_UPDATE,
                            f"Suggested update: {app.job_title} at {app.company_name} -> {status.value}",
                            f"Based on an email: {reason}\nAccept or dismiss it in your applications.",
                            data={"application_id": str(app.id), "suggested_status": status.value},
                            dedup_key=f"inbox:{msg.message_id[:120]}:{app.id}")
        suggestions += int(note is not None)
    return {"status": "OK", "messages": len(messages), "suggestions": suggestions}
