"""Helpers shared by routers."""

from __future__ import annotations

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from models import EmailNotification
from services import notifications


def dispatch_queued_emails(db: Session, background: BackgroundTasks, since_id: int) -> None:
    """Schedule delivery of emails queued (and committed) by this request."""
    ids = db.scalars(
        select(EmailNotification.id).where(
            EmailNotification.id > since_id, EmailNotification.status == "queued"
        )
    ).all()
    for note_id in ids:
        background.add_task(notifications.deliver, note_id)


def email_watermark(db: Session) -> int:
    from sqlalchemy import func

    return int(db.scalar(select(func.coalesce(func.max(EmailNotification.id), 0))) or 0)
