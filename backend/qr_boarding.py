"""Dynamic cryptographic QR boarding engine and replay-proof validation (TAP-97)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from datetime import datetime, timezone

QR_TTL_SECONDS = 30


def _get_qr_secret() -> bytes:
    return os.environ.get("TAPRIDE_QR_SECRET", "tapride-dev-qr-secret-key").encode("utf-8")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_boarding_db(conn: sqlite3.Connection) -> None:
    """Create tables for one-time QR nonces and boarding events."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS qr_nonces (
            nonce TEXT PRIMARY KEY,
            expires_at INTEGER NOT NULL,
            used_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS boarding_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            passenger_id INTEGER NOT NULL,
            conductor_id INTEGER NOT NULL,
            route_id TEXT NOT NULL,
            stage_from TEXT NOT NULL,
            stage_to TEXT NOT NULL,
            fare REAL NOT NULL,
            balance_after REAL NOT NULL,
            nonce TEXT NOT NULL UNIQUE,
            boarded_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def generate_qr_token(passenger_id: int, route_id: str, now: int | None = None) -> dict:
    """Generate an HMAC-SHA256 signed rolling QR token valid for 30 seconds."""
    if passenger_id <= 0:
        raise ValueError("passenger_id must be positive")
    if not route_id.strip():
        raise ValueError("route_id is required")

    issued_at = int(time.time()) if now is None else int(now)
    expires_at = issued_at + QR_TTL_SECONDS
    nonce = secrets.token_urlsafe(16)

    payload = {
        "passenger_id": passenger_id,
        "route_id": route_id.strip(),
        "iat": issued_at,
        "exp": expires_at,
        "nonce": nonce,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("ascii").rstrip("=")
    signature = hmac.new(_get_qr_secret(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()

    return {
        "token": f"{payload_b64}.{signature}",
        "passenger_id": passenger_id,
        "route_id": route_id.strip(),
        "expires_at": expires_at,
        "expires_in": QR_TTL_SECONDS,
        "nonce": nonce,
    }


def _decode_and_verify_token(token: str, now: int | None = None) -> dict:
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError("Invalid QR token format")

    payload_b64, provided_sig = parts
    expected_sig = hmac.new(_get_qr_secret(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise ValueError("Invalid QR token signature")

    padding = "=" * (-len(payload_b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(payload_b64 + padding).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Malformed QR token payload") from exc

    current_ts = int(time.time()) if now is None else int(now)
    if int(payload.get("exp", 0)) < current_ts:
        raise ValueError("QR token has expired")

    if not payload.get("nonce") or not payload.get("passenger_id"):
        raise ValueError("QR token missing required claims")

    return payload


def verify_and_consume_qr_token(
    conn: sqlite3.Connection,
    token: str,
    conductor_id: int,
    stage_from: str,
    stage_to: str,
    fare: float,
    now: int | None = None,
) -> dict:
    """Verify QR signature, reject replays, deduct fare atomically, and log boarding."""
    if fare <= 0:
        raise ValueError("fare must be positive")
    if conductor_id <= 0:
        raise ValueError("conductor_id must be positive")

    payload = _decode_and_verify_token(token, now=now)
    passenger_id = int(payload["passenger_id"])
    route_id = str(payload["route_id"])
    nonce = str(payload["nonce"])
    expires_at = int(payload["exp"])
    boarded_at = _now_iso()

    with conn:
        existing_nonce = conn.execute(
            "SELECT nonce FROM qr_nonces WHERE nonce = ?",
            (nonce,),
        ).fetchone()
        if existing_nonce is not None:
            raise ValueError("QR token already used")

        wallet_row = conn.execute(
            "SELECT balance FROM wallets WHERE passenger_id = ?",
            (passenger_id,),
        ).fetchone()
        current_balance = float(wallet_row[0]) if wallet_row is not None else 0.0
        if current_balance < fare:
            raise ValueError("Insufficient wallet balance")

        new_balance = round(current_balance - fare, 2)
        conn.execute(
            "UPDATE wallets SET balance = ?, updated_at = ? WHERE passenger_id = ?",
            (new_balance, boarded_at, passenger_id),
        )
        conn.execute(
            "INSERT INTO qr_nonces (nonce, expires_at, used_at) VALUES (?, ?, ?)",
            (nonce, expires_at, boarded_at),
        )
        cursor = conn.execute(
            """
            INSERT INTO boarding_events (
                passenger_id, conductor_id, route_id, stage_from, stage_to,
                fare, balance_after, nonce, boarded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                passenger_id,
                conductor_id,
                route_id,
                stage_from.strip(),
                stage_to.strip(),
                round(fare, 2),
                new_balance,
                nonce,
                boarded_at,
            ),
        )

    return {
        "boarding_id": cursor.lastrowid,
        "status": "BOARDED",
        "passenger_id": passenger_id,
        "conductor_id": conductor_id,
        "route_id": route_id,
        "stage_from": stage_from.strip(),
        "stage_to": stage_to.strip(),
        "fare_deducted": round(fare, 2),
        "balance_after": new_balance,
        "nonce": nonce,
        "boarded_at": boarded_at,
    }
