"""Audit logging (FR-28, FR-30, SRS 3.1.8: retained indefinitely)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from models import AuditLog, User


def record(
    db: Session,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: Any,
    *,
    category: str | None = None,
    details: str | None = None,
    before: dict | None = None,
    after: dict | None = None,
) -> AuditLog:
    """Append an audit entry in the caller's transaction (commits with it)."""
    entry = AuditLog(
        actor_user_id=actor.id if actor else None,
        actor_name=actor.full_name if actor else "System",
        action=action,
        category=category,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=details,
        before_data=_jsonable(before),
        after_data=_jsonable(after),
    )
    db.add(entry)
    return entry


def _jsonable(value: dict | None) -> dict | None:
    if value is None:
        return None
    out: dict[str, Any] = {}
    for key, item in value.items():
        if isinstance(item, dict):
            out[key] = _jsonable(item)
        elif isinstance(item, (str, int, float, bool)) or item is None:
            out[key] = item
        else:
            out[key] = str(item)
    return out
