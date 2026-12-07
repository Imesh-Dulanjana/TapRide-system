"""Transactional email through the Brevo API (FR-34 receipts, FR-35 alerts).

Emails are written to ``email_notifications`` in the caller's database
transaction (status ``queued``) and delivered after commit. A row is marked
``sent`` only when Brevo returns HTTP 2xx; any other outcome is recorded as
``failed`` (with the error) or ``not_configured`` so the UI never reports a
delivery that did not happen. Failed emails can be retried by an
administrator.
"""

from __future__ import annotations

import html
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from config import get_settings
from database import get_session_factory
from models import EmailNotification, User
from services import settings_store

logger = logging.getLogger("tapride.notifications")

MAX_ATTEMPTS = 5


def queue_email(
    db: Session,
    user: User | None,
    kind: str,
    subject: str,
    body_html: str,
    *,
    recipient: str | None = None,
) -> EmailNotification | None:
    """Queue an email in the current transaction.

    Account alerts honour the administrator's ``notifications.emailAlerts`` /
    ``securityAlerts`` settings; journey receipts (FR-34) are always queued.
    """
    if kind in {"topup", "low_balance"} and not settings_store.get(db, "notifications.emailAlerts"):
        return None
    if kind == "password_changed" and not settings_store.get(db, "notifications.securityAlerts"):
        return None

    to = recipient or (user.email if user else None)
    note = EmailNotification(
        user_id=user.id if user else None,
        kind=kind,
        recipient=to,
        subject=subject,
        html_body=_wrap(subject, body_html),
        status="queued" if to else "no_recipient",
    )
    db.add(note)
    db.flush()
    return note


def _wrap(title: str, inner: str) -> str:
    return (
        "<div style=\"font-family:Arial,sans-serif;max-width:520px;margin:auto;color:#14213d\">"
        f"<h2 style=\"color:#2156e8\">{html.escape(title)}</h2>{inner}"
        "<p style=\"color:#8a96a9;font-size:12px\">TapRide academic prototype &middot; "
        "requires RTSA validation before production use.</p></div>"
    )


def deliver(notification_id: int) -> str:
    """Send one queued email in its own session. Returns the final status."""
    session = get_session_factory()()
    try:
        note = session.get(EmailNotification, notification_id, with_for_update=True)
        if note is None or note.status in {"sent", "no_recipient"}:
            return note.status if note else "missing"
        status = _send(note)
        session.commit()
        return status
    finally:
        session.close()


def _send(note: EmailNotification) -> str:
    settings = get_settings()
    note.attempts += 1
    if not settings.brevo_configured:
        note.status = "not_configured"
        note.last_error = "BREVO_API_KEY / EMAIL_SENDER_ADDRESS are not configured."
        return note.status
    try:
        response = httpx.post(
            f"{settings.brevo_api_base}/v3/smtp/email",
            headers={
                "api-key": settings.brevo_api_key.get_secret_value(),  # type: ignore[union-attr]
                "accept": "application/json",
                "content-type": "application/json",
            },
            json={
                "sender": {
                    "name": settings.email_sender_name,
                    "email": settings.email_sender_address,
                },
                "to": [{"email": note.recipient}],
                "subject": note.subject,
                "htmlContent": note.html_body,
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        note.status = "failed"
        note.last_error = f"Network error contacting Brevo: {exc.__class__.__name__}"
        logger.warning("Brevo delivery failed for notification %s: %s", note.id, note.last_error)
        return note.status

    if 200 <= response.status_code < 300:
        note.status = "sent"
        note.sent_at = datetime.now(timezone.utc)
        note.last_error = None
        try:
            note.provider_message_id = response.json().get("messageId")
        except ValueError:
            note.provider_message_id = None
    else:
        note.status = "failed"
        note.last_error = f"Brevo returned HTTP {response.status_code}: {response.text[:300]}"
        logger.warning("Brevo rejected notification %s: HTTP %s", note.id, response.status_code)
    return note.status


def retry(db: Session, notification_id: int) -> EmailNotification:
    from deps import AppError

    note = db.get(EmailNotification, notification_id, with_for_update=True)
    if note is None:
        raise AppError(404, "Notification not found.")
    if note.status == "sent":
        raise AppError(409, "This email was already delivered.")
    if note.status == "no_recipient":
        raise AppError(409, "The user has no email address on file.")
    if note.attempts >= MAX_ATTEMPTS:
        raise AppError(409, "Maximum delivery attempts reached.")
    _send(note)
    db.commit()
    return note


def esc(value: object) -> str:
    return html.escape(str(value))
