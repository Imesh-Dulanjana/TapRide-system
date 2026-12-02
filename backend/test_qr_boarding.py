"""Unit tests for TAP-97 (Dynamic Cryptographic QR Boarding)."""

import sqlite3
import pytest

from wallet_db import create_passenger, init_db, record_topup, get_wallet_balance
from qr_boarding import generate_qr_token, init_boarding_db, verify_and_consume_qr_token


def _make_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)
    init_boarding_db(conn)
    return conn


def test_qr_token_generation_and_valid_boarding() -> None:
    conn = _make_db()
    pid = create_passenger(conn, "p101@tapride.lk")
    record_topup(conn, passenger_id=pid, amount=500.0, reference="INIT")

    qr = generate_qr_token(passenger_id=pid, route_id="R-138", now=1_700_000_000)
    assert qr["expires_in"] == 30
    assert "." in qr["token"]

    result = verify_and_consume_qr_token(
        conn,
        token=qr["token"],
        conductor_id=12,
        stage_from="Anuradhapura",
        stage_to="Polonnaruwa",
        fare=150.0,
        now=1_700_000_010,
    )
    assert result["status"] == "BOARDED"
    assert result["fare_deducted"] == 150.0
    assert result["balance_after"] == 350.0
    assert get_wallet_balance(conn, pid) == 350.0


def test_qr_token_rejects_replay_expired_and_tampered() -> None:
    conn = _make_db()
    pid = create_passenger(conn, "p102@tapride.lk")
    record_topup(conn, passenger_id=pid, amount=500.0, reference="INIT")

    qr = generate_qr_token(passenger_id=pid, route_id="R-138", now=1_700_000_000)

    verify_and_consume_qr_token(
        conn, token=qr["token"], conductor_id=12,
        stage_from="A", stage_to="B", fare=50.0, now=1_700_000_005,
    )

    with pytest.raises(ValueError, match="already used"):
        verify_and_consume_qr_token(
            conn, token=qr["token"], conductor_id=12,
            stage_from="A", stage_to="B", fare=50.0, now=1_700_000_006,
        )

    qr_exp = generate_qr_token(passenger_id=pid, route_id="R-138", now=1_700_000_000)
    with pytest.raises(ValueError, match="expired"):
        verify_and_consume_qr_token(
            conn, token=qr_exp["token"], conductor_id=12,
            stage_from="A", stage_to="B", fare=50.0, now=1_700_000_031,
        )

    tampered = qr_exp["token"][:-4] + "dead"
    with pytest.raises(ValueError, match="signature"):
        verify_and_consume_qr_token(
            conn, token=tampered, conductor_id=12,
            stage_from="A", stage_to="B", fare=50.0, now=1_700_000_005,
        )
