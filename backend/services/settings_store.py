"""System settings persisted as a single JSONB row (TAP-92 contract).

The payload keeps the TAP-92 shape. Fields that the backend actually enforces
are listed in ``ENFORCED_FIELDS``; the rest are stored administrator
preferences (see README "System settings").

Removed from the original TAP-92 draft because the prototype cannot enforce
them and showing them would be misleading: ``security.twoFactorRequired``,
``security.restrictLoginToAdminNetwork`` and ``security.sessionTimeoutMinutes``
(session expiry is fixed by FR-2: 24 h passengers, 8 h staff).
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from deps import AppError
from models import SystemSettings, User
from services import audit

DEFAULT_SETTINGS: dict[str, Any] = {
    "general": {
        "systemName": "TapRide",
        "timeZone": "Asia/Colombo",
        "currency": "LKR",
        "language": "en",
    },
    "operational": {
        "realTimeMonitoring": True,
        "automaticSettlement": False,
        "requireRouteApproval": True,
        # Open journeys older than this become "Exception" for admin review.
        "openJourneyTimeoutHours": 6,
    },
    "notifications": {
        "emailAlerts": True,
        "smsAlerts": False,
        "settlementNotifications": True,
        "securityAlerts": True,
        "digestFrequency": "daily",
        # FR-35 low balance warning threshold (LKR, available balance).
        "lowBalanceThreshold": 200,
    },
    "security": {
        "passwordExpiryDays": 90,
    },
    "userManagement": {
        "defaultNewUserRole": "viewer",
        "requireEmailVerification": False,
        "autoApproveBusOwners": False,
        "allowConcurrentSessions": True,
    },
    "payment": {
        "primaryGateway": "stripe",
        "enableCardPayments": True,
        "settlementSchedule": "monthly",
        "minimumSettlementAmount": 1000,
    },
    "route": {
        "allowRouteCreation": True,
        "routeChangeGraceHours": 24,
        "autoPublishFares": True,
        "defaultFareCurrency": "LKR",
    },
}

ENFORCED_FIELDS = {
    "operational.openJourneyTimeoutHours",
    "notifications.emailAlerts",
    "notifications.securityAlerts",
    "notifications.lowBalanceThreshold",
    "userManagement.autoApproveBusOwners",
    "payment.enableCardPayments",
}

ENUMS: dict[str, set[str]] = {
    "general.timeZone": {"Asia/Colombo", "Asia/Kolkata", "Asia/Dubai", "Asia/Singapore",
                         "Europe/London", "UTC"},
    "general.currency": {"LKR"},
    "general.language": {"en", "si", "ta"},
    "notifications.digestFrequency": {"daily", "weekly", "never"},
    "userManagement.defaultNewUserRole": {"viewer", "operator", "admin"},
    "payment.primaryGateway": {"stripe"},
    "payment.settlementSchedule": {"daily", "weekly", "monthly"},
    "route.defaultFareCurrency": {"LKR"},
}

POSITIVE_INTS = {
    "operational.openJourneyTimeoutHours",
    "notifications.lowBalanceThreshold",
    "security.passwordExpiryDays",
    "payment.minimumSettlementAmount",
    "route.routeChangeGraceHours",
}

CATEGORY_SLUG = {
    "general": "general",
    "operational": "general",
    "notifications": "notifications",
    "security": "security",
    "userManagement": "user-management",
    "payment": "payment",
    "route": "route",
}

LABELS = {
    "systemName": "System name",
    "timeZone": "Time zone",
    "openJourneyTimeoutHours": "Open journey timeout (hours)",
    "lowBalanceThreshold": "Low balance threshold (LKR)",
    "autoApproveBusOwners": "Auto-approve bus owners",
}


def _load_row(db: Session) -> SystemSettings:
    row = db.get(SystemSettings, 1)
    if row is None:
        row = SystemSettings(id=1, data=copy.deepcopy(DEFAULT_SETTINGS))
        db.add(row)
        db.flush()
    return row


def current(db: Session) -> dict[str, Any]:
    """Settings merged over defaults (new keys appear without a migration)."""
    row = _load_row(db)
    merged = copy.deepcopy(DEFAULT_SETTINGS)
    for section, values in (row.data or {}).items():
        if section in merged and isinstance(values, dict):
            for key, value in values.items():
                if key in merged[section]:
                    merged[section][key] = value
    return merged


def get(db: Session, path: str) -> Any:
    section, key = path.split(".")
    return current(db)[section][key]


def as_payload(db: Session) -> dict[str, Any]:
    row = _load_row(db)
    data = current(db)
    data["last_updated_at"] = _iso(row.updated_at)
    return data


def _iso(value: datetime | None) -> str:
    value = value or datetime.now(timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def validate(payload: dict[str, Any]) -> dict[str, Any]:
    clean = copy.deepcopy(DEFAULT_SETTINGS)
    for section, defaults in DEFAULT_SETTINGS.items():
        incoming = payload.get(section)
        if not isinstance(incoming, dict):
            raise AppError(422, f"{section} settings are missing.")
        for key, default in defaults.items():
            path = f"{section}.{key}"
            if key not in incoming:
                raise AppError(422, f"{path} is required.")
            value = incoming[key]
            if isinstance(default, bool):
                if not isinstance(value, bool):
                    raise AppError(422, f"{path} must be true or false.")
            elif isinstance(default, int):
                if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                    raise AppError(422, f"{path} must be a positive whole number.")
                if path == "operational.openJourneyTimeoutHours" and value > 72:
                    raise AppError(422, "Open journey timeout must be 72 hours or less.")
            else:
                if not isinstance(value, str):
                    raise AppError(422, f"{path} must be text.")
                value = value.strip()
                if path in ENUMS and value not in ENUMS[path]:
                    raise AppError(422, f"{path} must be one of: {', '.join(sorted(ENUMS[path]))}.")
                if path == "general.systemName" and not (1 <= len(value) <= 60):
                    raise AppError(422, "System name is required and must be 60 characters or fewer.")
            clean[section][key] = value
    return clean


def update(db: Session, actor: User, payload: dict[str, Any]) -> dict[str, Any]:
    clean = validate(payload)
    row = _load_row(db)
    before = current(db)
    changes_by_category: dict[str, list[dict[str, str]]] = {}
    for section, values in clean.items():
        for key, value in values.items():
            old = before[section][key]
            if old != value:
                changes_by_category.setdefault(CATEGORY_SLUG[section], []).append(
                    {"field": LABELS.get(key, key), "from": str(old), "to": str(value)}
                )
    row.data = clean
    row.updated_by = actor.id
    row.updated_at = datetime.now(timezone.utc)
    for category, changes in changes_by_category.items():
        details = "; ".join(f"{c['field']}: {c['from']} -> {c['to']}" for c in changes)
        audit.record(
            db, actor, "settings.updated", "system_settings", 1,
            category=category, details=details,
            after={"changes": {str(i): c for i, c in enumerate(changes)}},
        )
    db.commit()
    return as_payload(db)
