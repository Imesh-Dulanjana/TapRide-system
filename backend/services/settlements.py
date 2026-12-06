"""Owner settlement payout batches and statutory tax report (TAP-98).

Ported unchanged in behaviour from the original SQLite module
(``backend/settlements.py``) to the PostgreSQL ORM. The commission and levy
rates are the values chosen by the team in TAP-98; they are not defined by the
SRS and must be confirmed with RTSA before any real use. Payout batches are
recorded only - no money is moved by this prototype.
"""

from __future__ import annotations

import csv
import io
import re
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from deps import AppError
from models import BusOwner, Settlement, User
from services import audit
from services.wallet import money

PLATFORM_COMMISSION_RATE = 0.05  # 5% platform commission (TAP-98)
STATUTORY_TAX_RATE = 0.02        # 2% transit authority levy (TAP-98)

_PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _period(value: str) -> str:
    value = (value or "").strip()
    if not _PERIOD.match(value):
        raise AppError(422, "period_month must be in YYYY-MM format.")
    return value


def disburse_settlement(db: Session, actor: User, owner_id: int, gross_amount: float,
                        bank_account: str, period_month: str) -> dict:
    owner = db.get(BusOwner, owner_id)
    if owner is None or owner.status != "approved":
        raise AppError(404, "Approved bus owner not found.")
    if gross_amount <= 0:
        raise AppError(422, "gross_amount must be positive.")
    bank_account = (bank_account or "").strip()
    if not bank_account:
        raise AppError(422, "bank_account is required.")
    period = _period(period_month)

    gross = money(gross_amount)
    commission = money(gross * money(PLATFORM_COMMISSION_RATE))
    tax = money(gross * money(STATUTORY_TAX_RATE))
    net = gross - commission - tax
    row = Settlement(
        batch_ref=f"STL-{period.replace('-', '')}-{owner_id}-{secrets.token_hex(4).upper()}",
        owner_id=owner_id,
        period_month=period,
        gross_amount=gross,
        commission_amount=commission,
        tax_amount=tax,
        net_payout=net,
        bank_account=bank_account,
        status="PROCESSING",
        created_by=actor.id,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, "settlement.disbursed", "settlement", row.batch_ref, category="payment",
                 details=f"{owner.business_name} {period}: gross Rs. {gross:,.2f}, net Rs. {net:,.2f}")
    db.commit()
    return payload(row)


def process_payout_webhook(db: Session, batch_ref: str, status: str,
                           gateway_reference: str | None) -> dict:
    normalized = (status or "").strip().upper()
    if normalized not in {"COMPLETED", "FAILED"}:
        raise AppError(422, "status must be COMPLETED or FAILED.")
    row = db.scalar(select(Settlement).where(Settlement.batch_ref == batch_ref.strip()).with_for_update())
    if row is None:
        raise AppError(404, "Settlement batch not found.")
    if row.status != "PROCESSING":
        raise AppError(409, f"Settlement batch is already {row.status}.")
    row.status = normalized
    row.gateway_reference = gateway_reference
    audit.record(db, None, "settlement.status", "settlement", row.batch_ref, category="payment",
                 details=f"Payout gateway reported {normalized}")
    db.commit()
    return payload(row)


def generate_tax_report(db: Session, period_month: str) -> dict:
    period = _period(period_month)
    rows = db.scalars(select(Settlement).where(Settlement.period_month == period).order_by(Settlement.id)).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["batch_ref", "owner_id", "gross_amount", "commission_amount", "tax_amount",
                     "net_payout", "status", "created_at"])
    for r in rows:
        writer.writerow([r.batch_ref, r.owner_id, r.gross_amount, r.commission_amount, r.tax_amount,
                         r.net_payout, r.status, r.created_at.isoformat()])
    return {
        "period_month": period,
        "settlement_count": len(rows),
        "total_gross": float(sum(money(r.gross_amount) for r in rows)),
        "total_commission": float(sum(money(r.commission_amount) for r in rows)),
        "total_tax": float(sum(money(r.tax_amount) for r in rows)),
        "total_net_payout": float(sum(money(r.net_payout) for r in rows)),
        "tax_rate": STATUTORY_TAX_RATE,
        "commission_rate": PLATFORM_COMMISSION_RATE,
        "csv_export": buf.getvalue(),
        "settlements": [payload(r) for r in rows],
    }


def payload(row: Settlement) -> dict:
    return {
        "id": row.id,
        "batch_ref": row.batch_ref,
        "owner_id": row.owner_id,
        "period_month": row.period_month,
        "gross_amount": float(row.gross_amount),
        "commission_amount": float(row.commission_amount),
        "tax_amount": float(row.tax_amount),
        "net_payout": float(row.net_payout),
        "bank_account": row.bank_account,
        "status": row.status,
        "gateway_reference": row.gateway_reference,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
