"""Wallet top-ups through Stripe Checkout in sandbox/test mode (FR-4, UC-01).

Flow
1. ``create_topup`` records a ``pending`` top-up and creates a Stripe Checkout
   Session. The passenger pays on Stripe's hosted page, so card data never
   reaches TapRide (SRS 4.1.3 / 4.1.4).
2. The wallet is credited only after Stripe confirms ``payment_status=paid``:
   either the signed ``checkout.session.completed`` webhook or a server-side
   session lookup when the passenger returns (``confirm_topup``).
3. ``_complete`` is idempotent: the top-up row is locked and can be credited
   once, so a webhook and a return-page check racing each other cannot double
   credit the wallet.

Failed, cancelled or expired sessions never change the balance.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import get_settings
from deps import AppError
from models import Passenger, Topup, User
from services import notifications, settings_store, wallet as wallet_svc
from services.wallet import money

logger = logging.getLogger("tapride.payments")

# Stripe amounts are in the currency's minor unit; LKR has two decimals.
MINOR_UNITS = 100


class StripeError(RuntimeError):
    pass


def _stripe_request(method: str, path: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = get_settings()
    if not settings.stripe_configured:
        raise AppError(503, "Card top-ups are not available: Stripe is not configured on the server.")
    key = settings.stripe_secret_key.get_secret_value()  # type: ignore[union-attr]
    if not key.startswith(("sk_test_", "rk_test_")) :
        raise AppError(503, "Only Stripe test-mode keys are allowed in this prototype.")
    try:
        response = httpx.request(
            method,
            f"{settings.stripe_api_base}{path}",
            data=data,
            auth=(key, ""),
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        logger.warning("Stripe request failed: %s", exc.__class__.__name__)
        raise AppError(502, "Could not reach the payment gateway. Please try again.") from exc
    try:
        body = response.json()
    except ValueError as exc:
        raise AppError(502, "Unexpected response from the payment gateway.") from exc
    if response.status_code >= 400:
        message = body.get("error", {}).get("message", "Payment gateway error.")
        logger.warning("Stripe error %s: %s", response.status_code, message)
        raise AppError(502, f"Payment gateway error: {message}")
    return body


def create_topup(db: Session, user: User, passenger: Passenger, amount: int) -> Topup:
    settings = get_settings()
    if not settings_store.get(db, "payment.enableCardPayments"):
        raise AppError(503, "Card top-ups are temporarily disabled by the administrator.")
    if not (settings.topup_min_amount <= amount <= settings.topup_max_amount):
        raise AppError(
            422,
            f"Top-up amount must be between Rs. {settings.topup_min_amount:,} "
            f"and Rs. {settings.topup_max_amount:,}.",
        )
    wallet = wallet_svc.wallet_for_passenger(db, passenger.id)
    if wallet.status != "active":
        raise AppError(403, f"Your wallet is {wallet.status}; top-ups are not allowed.")

    topup = Topup(wallet_id=wallet.id, amount=money(amount), currency="LKR", status="pending")
    db.add(topup)
    db.flush()

    base = settings.frontend_base_url.rstrip("/")
    session = _stripe_request(
        "POST",
        "/v1/checkout/sessions",
        {
            "mode": "payment",
            "client_reference_id": str(topup.reference),
            "metadata[topup_reference]": str(topup.reference),
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": settings.stripe_currency,
            "line_items[0][price_data][unit_amount]": str(amount * MINOR_UNITS),
            "line_items[0][price_data][product_data][name]": "TapRide wallet top-up",
            "success_url": f"{base}/passenger/topup/return?topup={topup.reference}",
            "cancel_url": f"{base}/passenger/topup/return?topup={topup.reference}&cancelled=1",
            **({"customer_email": user.email} if user.email else {}),
        },
    )
    topup.provider_session_id = session["id"]
    topup.checkout_url = session.get("url")
    db.commit()
    return topup


def _complete(db: Session, topup: Topup, session: dict[str, Any]) -> Topup:
    """Credit the wallet for a paid session exactly once. ``topup`` is locked."""
    if topup.status == "completed":
        return topup
    if session.get("payment_status") != "paid":
        return topup
    expected_minor = int(money(topup.amount) * MINOR_UNITS)
    if int(session.get("amount_total") or 0) != expected_minor or str(
        session.get("currency", "")
    ).lower() != get_settings().stripe_currency:
        topup.status = "failed"
        topup.failure_reason = "Amount or currency mismatch with the gateway record."
        logger.error("Top-up %s amount mismatch: %s", topup.reference, session.get("amount_total"))
        return topup

    wallet = wallet_svc.lock_wallet(db, topup.wallet_id)
    wallet_svc.credit(db, wallet, money(topup.amount), "topup", topup_id=topup.id,
                      description="Wallet top-up (Stripe test mode)")
    topup.status = "completed"
    topup.provider_payment_intent = session.get("payment_intent")
    topup.completed_at = datetime.now(timezone.utc)

    passenger = db.get(Passenger, wallet.passenger_id)
    user = db.get(User, passenger.user_id) if passenger else None
    if user is not None:
        notifications.queue_email(
            db, user, "topup", "TapRide top-up successful",
            f"<p>Hi {notifications.esc(user.full_name)},</p><p>Rs. {topup.amount:,.2f} was added "
            f"to your wallet. New balance: <b>Rs. {wallet.balance:,.2f}</b>.</p>"
            f"<p>Reference: {topup.reference}</p>",
        )
        wallet_svc.check_low_balance(db, wallet, passenger, user)
    return topup


def _mark_unpaid(topup: Topup, session: dict[str, Any]) -> None:
    if topup.status != "pending":
        return
    if session.get("status") == "expired":
        topup.status = "expired"
        topup.failure_reason = "Checkout session expired before payment."


def confirm_topup(db: Session, passenger: Passenger, reference: str, *, cancelled: bool = False) -> Topup:
    """Return-page check: ask Stripe for the session state; never trust the URL."""
    topup = db.scalar(select(Topup).where(Topup.reference == reference).with_for_update())
    wallet = wallet_svc.wallet_for_passenger(db, passenger.id)
    if topup is None or topup.wallet_id != wallet.id:
        raise AppError(404, "Top-up not found.")
    if topup.status == "pending" and topup.provider_session_id:
        session = _stripe_request("GET", f"/v1/checkout/sessions/{topup.provider_session_id}")
        if session.get("payment_status") == "paid":
            _complete(db, topup, session)
        elif cancelled:
            topup.status = "cancelled"
            topup.failure_reason = "Payment was cancelled on the checkout page."
            if session.get("status") == "open":
                try:
                    _stripe_request("POST", f"/v1/checkout/sessions/{topup.provider_session_id}/expire")
                except AppError:
                    pass
        else:
            _mark_unpaid(topup, session)
    db.commit()
    return topup


def verify_webhook(payload: bytes, signature_header: str | None, tolerance: int = 300) -> dict[str, Any]:
    """Verify a Stripe-Signature header (``t=...,v1=...``) with the endpoint secret."""
    settings = get_settings()
    if not settings.stripe_webhook_secret or not settings.stripe_webhook_secret.get_secret_value():
        raise AppError(503, "Stripe webhook secret is not configured.")
    if not signature_header:
        raise AppError(400, "Missing Stripe-Signature header.")
    parts = dict(
        item.split("=", 1) for item in signature_header.split(",") if "=" in item
    )
    signatures = [v for k, v in (item.split("=", 1) for item in signature_header.split(",") if "=" in item) if k == "v1"]
    try:
        timestamp = int(parts.get("t", ""))
    except ValueError as exc:
        raise AppError(400, "Invalid Stripe-Signature timestamp.") from exc
    if abs(time.time() - timestamp) > tolerance:
        raise AppError(400, "Stripe webhook timestamp outside tolerance.")
    secret = settings.stripe_webhook_secret.get_secret_value().encode("utf-8")
    expected = hmac.new(secret, f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in signatures):
        raise AppError(400, "Invalid Stripe webhook signature.")
    try:
        return json.loads(payload)
    except ValueError as exc:
        raise AppError(400, "Invalid webhook payload.") from exc


def handle_webhook(db: Session, event: dict[str, Any]) -> str:
    event_type = event.get("type", "")
    session = event.get("data", {}).get("object", {})
    reference = (session.get("metadata") or {}).get("topup_reference") or session.get("client_reference_id")
    if not reference or not event_type.startswith("checkout.session."):
        return "ignored"
    topup = db.scalar(select(Topup).where(Topup.reference == reference).with_for_update())
    if topup is None or topup.provider_session_id != session.get("id"):
        return "unknown_topup"
    if event_type in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}:
        _complete(db, topup, session)
    elif event_type == "checkout.session.async_payment_failed" and topup.status == "pending":
        topup.status = "failed"
        topup.failure_reason = "The payment failed at the gateway."
    elif event_type == "checkout.session.expired":
        _mark_unpaid(topup, {"status": "expired"})
    db.commit()
    return topup.status


def topup_payload(topup: Topup) -> dict[str, Any]:
    return {
        "reference": str(topup.reference),
        "amount": float(topup.amount),
        "currency": topup.currency,
        "status": topup.status,
        "checkout_url": topup.checkout_url if topup.status == "pending" else None,
        "failure_reason": topup.failure_reason,
        "created_at": topup.created_at.isoformat() if topup.created_at else None,
        "completed_at": topup.completed_at.isoformat() if topup.completed_at else None,
    }
