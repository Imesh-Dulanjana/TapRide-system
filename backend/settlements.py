"""Automated bank settlement disbursement and statutory tax compliance (TAP-98)."""

from __future__ import annotations

import csv
import io
import secrets
import sqlite3
from datetime import datetime, timezone

PLATFORM_COMMISSION_RATE = 0.05  # 5% platform commission
STATUTORY_TAX_RATE = 0.02        # 2% transit authority levy


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_settlements_db(conn: sqlite3.Connection) -> None:
    """Create settlements ledger table."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS settlements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_ref TEXT NOT NULL UNIQUE,
            owner_id INTEGER NOT NULL,
            period_month TEXT NOT NULL,
            gross_amount REAL NOT NULL,
            commission_amount REAL NOT NULL,
            tax_amount REAL NOT NULL,
            net_payout REAL NOT NULL,
            bank_account TEXT NOT NULL,
            status TEXT NOT NULL,
            gateway_reference TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def disburse_settlement(
    conn: sqlite3.Connection,
    owner_id: int,
    gross_amount: float,
    bank_account: str,
    period_month: str,
) -> dict:
    """Calculate commission/tax deductions and create a bank payout batch."""
    if owner_id <= 0:
        raise ValueError("owner_id must be positive")
    if gross_amount <= 0:
        raise ValueError("gross_amount must be positive")
    if not bank_account.strip():
        raise ValueError("bank_account is required")
    if len(period_month.strip()) != 7 or period_month[4] != "-":
        raise ValueError("period_month must be in YYYY-MM format")

    commission_amount = round(gross_amount * PLATFORM_COMMISSION_RATE, 2)
    tax_amount = round(gross_amount * STATUTORY_TAX_RATE, 2)
    net_payout = round(gross_amount - commission_amount - tax_amount, 2)

    batch_ref = f"STL-{period_month.replace('-', '')}-{owner_id}-{secrets.token_hex(4).upper()}"
    now = _now_iso()

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO settlements (
                batch_ref, owner_id, period_month, gross_amount,
                commission_amount, tax_amount, net_payout,
                bank_account, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                batch_ref,
                owner_id,
                period_month.strip(),
                round(gross_amount, 2),
                commission_amount,
                tax_amount,
                net_payout,
                bank_account.strip(),
                "PROCESSING",
                now,
                now,
            ),
        )

    return {
        "id": cursor.lastrowid,
        "batch_ref": batch_ref,
        "owner_id": owner_id,
        "period_month": period_month.strip(),
        "gross_amount": round(gross_amount, 2),
        "commission_amount": commission_amount,
        "tax_amount": tax_amount,
        "net_payout": net_payout,
        "bank_account": bank_account.strip(),
        "status": "PROCESSING",
        "created_at": now,
    }


def process_payout_webhook(
    conn: sqlite3.Connection,
    batch_ref: str,
    status: str,
    gateway_reference: str | None = None,
) -> dict:
    """Update settlement ledger status (COMPLETED / FAILED) from bank webhook."""
    normalized_status = status.strip().upper()
    if normalized_status not in ("COMPLETED", "FAILED"):
        raise ValueError("status must be COMPLETED or FAILED")

    now = _now_iso()
    with conn:
        cursor = conn.execute(
            """
            UPDATE settlements
            SET status = ?, gateway_reference = ?, updated_at = ?
            WHERE batch_ref = ?
            """,
            (normalized_status, gateway_reference, now, batch_ref.strip()),
        )
        if cursor.rowcount == 0:
            raise ValueError("Settlement batch not found")

        row = conn.execute(
            """
            SELECT id, batch_ref, owner_id, period_month, gross_amount,
                   commission_amount, tax_amount, net_payout, status,
                   gateway_reference, updated_at
            FROM settlements WHERE batch_ref = ?
            """,
            (batch_ref.strip(),),
        ).fetchone()

    return {
        "id": row[0],
        "batch_ref": row[1],
        "owner_id": row[2],
        "period_month": row[3],
        "gross_amount": row[4],
        "commission_amount": row[5],
        "tax_amount": row[6],
        "net_payout": row[7],
        "status": row[8],
        "gateway_reference": row[9],
        "updated_at": row[10],
    }


def generate_tax_report(conn: sqlite3.Connection, period_month: str) -> dict:
    """Generate monthly statutory tax & compliance audit report with CSV export."""
    if len(period_month.strip()) != 7 or period_month[4] != "-":
        raise ValueError("period_month must be in YYYY-MM format")

    rows = conn.execute(
        """
        SELECT batch_ref, owner_id, gross_amount, commission_amount,
               tax_amount, net_payout, status, created_at
        FROM settlements
        WHERE period_month = ?
        ORDER BY id ASC
        """,
        (period_month.strip(),),
    ).fetchall()

    total_gross = round(sum(float(r[2]) for r in rows), 2)
    total_commission = round(sum(float(r[3]) for r in rows), 2)
    total_tax = round(sum(float(r[4]) for r in rows), 2)
    total_net_payout = round(sum(float(r[5]) for r in rows), 2)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "batch_ref", "owner_id", "gross_amount",
        "commission_amount", "tax_amount", "net_payout", "status", "created_at",
    ])
    for r in rows:
        writer.writerow(r)

    return {
        "period_month": period_month.strip(),
        "settlement_count": len(rows),
        "total_gross": total_gross,
        "total_commission": total_commission,
        "total_tax": total_tax,
        "total_net_payout": total_net_payout,
        "tax_rate": STATUTORY_TAX_RATE,
        "commission_rate": PLATFORM_COMMISSION_RATE,
        "csv_export": buf.getvalue(),
    }
