"""Unit tests for TAP-98 (Automated Bank Settlement & Tax Compliance)."""

import sqlite3

from settlements import (
    disburse_settlement,
    generate_tax_report,
    init_settlements_db,
    process_payout_webhook,
)


def test_settlement_disbursement_webhook_and_tax_report() -> None:
    conn = sqlite3.connect(":memory:")
    init_settlements_db(conn)

    batch = disburse_settlement(
        conn,
        owner_id=7,
        gross_amount=10000.0,
        bank_account="BOC-001234567",
        period_month="2026-12",
    )
    assert batch["status"] == "PROCESSING"
    assert batch["commission_amount"] == 500.0
    assert batch["tax_amount"] == 200.0
    assert batch["net_payout"] == 9300.0

    updated = process_payout_webhook(
        conn,
        batch_ref=batch["batch_ref"],
        status="COMPLETED",
        gateway_reference="GW-TXN-9988",
    )
    assert updated["status"] == "COMPLETED"
    assert updated["gateway_reference"] == "GW-TXN-9988"

    report = generate_tax_report(conn, period_month="2026-12")
    assert report["settlement_count"] == 1
    assert report["total_gross"] == 10000.0
    assert report["total_commission"] == 500.0
    assert report["total_tax"] == 200.0
    assert report["total_net_payout"] == 9300.0
    assert batch["batch_ref"] in report["csv_export"]
