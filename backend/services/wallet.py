"""Wallet ledger operations (FR-3 to FR-6, FR-10, FR-12).

Every mutation locks the wallet row (``SELECT ... FOR UPDATE``) and writes the
balance change and its ledger entry in the same database transaction, so
concurrent requests cannot double-spend and the ledger never drifts from the
balance (SRS 4.1.4). Callers own the transaction and must ``commit``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from deps import AppError
from models import Passenger, User, Wallet, WalletHold, WalletTransaction
from services import notifications, settings_store

ZERO = Decimal("0.00")


def money(value: Decimal | int | float | str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def lock_wallet(db: Session, wallet_id: int) -> Wallet:
    wallet = db.scalar(select(Wallet).where(Wallet.id == wallet_id).with_for_update())
    if wallet is None:
        raise AppError(404, "Wallet not found.")
    return wallet


def wallet_for_passenger(db: Session, passenger_id: int, *, lock: bool = False) -> Wallet:
    stmt = select(Wallet).where(Wallet.passenger_id == passenger_id)
    if lock:
        stmt = stmt.with_for_update()
    wallet = db.scalar(stmt)
    if wallet is None:
        raise AppError(404, "Wallet not found.")
    return wallet


def create_wallet(db: Session, passenger: Passenger) -> Wallet:
    """FR-3: an empty wallet is created with every passenger account."""
    wallet = Wallet(passenger_id=passenger.id, balance=ZERO, held_balance=ZERO)
    db.add(wallet)
    db.flush()
    return wallet


def _entry(
    db: Session,
    wallet: Wallet,
    tx_type: str,
    amount: Decimal,
    *,
    journey_id: int | None = None,
    topup_id: int | None = None,
    description: str | None = None,
) -> WalletTransaction:
    tx = WalletTransaction(
        wallet_id=wallet.id,
        journey_id=journey_id,
        topup_id=topup_id,
        type=tx_type,
        amount=amount,
        balance_after=wallet.balance,
        held_after=wallet.held_balance,
        status="completed",
        description=description,
    )
    db.add(tx)
    db.flush()
    return tx


def available(wallet: Wallet) -> Decimal:
    return money(wallet.balance) - money(wallet.held_balance)


def credit(
    db: Session,
    wallet: Wallet,
    amount: Decimal,
    tx_type: str,
    *,
    description: str,
    journey_id: int | None = None,
    topup_id: int | None = None,
) -> WalletTransaction:
    """Add funds (top-up, refund or administrative adjustment). Wallet must be locked."""
    amount = money(amount)
    if amount <= ZERO:
        raise AppError(400, "Amount must be greater than zero.")
    if tx_type not in {"topup", "refund", "adjustment"}:
        raise AppError(400, "Unsupported credit type.")
    wallet.balance = money(wallet.balance) + amount
    wallet.updated_at = datetime.now(timezone.utc)
    return _entry(db, wallet, tx_type, amount, journey_id=journey_id, topup_id=topup_id,
                  description=description)


def place_hold(db: Session, wallet: Wallet, journey_id: int, amount: Decimal) -> WalletHold:
    """FR-10: reserve the maximum fare without deducting it. Wallet must be locked."""
    amount = money(amount)
    if wallet.status != "active":
        raise AppError(403, f"Your wallet is {wallet.status}.")
    if available(wallet) < amount:
        raise AppError(
            402,
            f"Insufficient balance. Rs. {amount:,.0f} is required for the maximum-fare hold; "
            f"available balance is Rs. {available(wallet):,.2f}. Please top up.",
        )
    wallet.held_balance = money(wallet.held_balance) + amount
    hold = WalletHold(wallet_id=wallet.id, journey_id=journey_id, amount=amount, status="active")
    db.add(hold)
    _entry(db, wallet, "hold", amount, journey_id=journey_id,
           description="Maximum-fare hold placed at boarding")
    return hold


def _active_hold(db: Session, journey_id: int) -> WalletHold:
    hold = db.scalar(
        select(WalletHold).where(WalletHold.journey_id == journey_id).with_for_update()
    )
    if hold is None or hold.status != "active":
        raise AppError(409, "This journey has no active fare hold; it may already be settled.")
    return hold


def capture_fare(
    db: Session, wallet: Wallet, journey_id: int, fare: Decimal, description: str
) -> tuple[Decimal, Decimal]:
    """FR-12: deduct the actual fare and release the rest of the hold.

    Returns ``(fare_charged, released_amount)``. Wallet must be locked.
    If the fare exceeds the hold (fare table raised mid-journey) the
    difference is taken from available balance when possible; otherwise the
    caller turns the journey into an exception.
    """
    fare = money(fare)
    hold = _active_hold(db, journey_id)
    hold_amount = money(hold.amount)
    if fare > hold_amount and available(wallet) + hold_amount < fare:
        raise AppError(402, "Fare exceeds the held amount and the available balance.")

    wallet.held_balance = money(wallet.held_balance) - hold_amount
    released = hold_amount - fare if fare < hold_amount else ZERO
    if released > ZERO:
        _entry(db, wallet, "hold_release", released, journey_id=journey_id,
               description="Unused maximum-fare hold released")
    if fare > ZERO:
        wallet.balance = money(wallet.balance) - fare
        _entry(db, wallet, "fare", fare, journey_id=journey_id, description=description)
    hold.status = "captured" if fare > ZERO else "released"
    hold.released_at = datetime.now(timezone.utc)
    wallet.updated_at = datetime.now(timezone.utc)
    return fare, released


def release_hold(db: Session, wallet: Wallet, journey_id: int, description: str) -> Decimal:
    """Release a whole hold with no fare charged (admin exception resolution)."""
    hold = _active_hold(db, journey_id)
    amount = money(hold.amount)
    wallet.held_balance = money(wallet.held_balance) - amount
    hold.status = "released"
    hold.released_at = datetime.now(timezone.utc)
    _entry(db, wallet, "hold_release", amount, journey_id=journey_id, description=description)
    return amount


def check_low_balance(db: Session, wallet: Wallet, passenger: Passenger, user: User) -> None:
    """FR-35: queue one low-balance alert each time available balance drops below the threshold."""
    threshold = money(settings_store.get(db, "notifications.lowBalanceThreshold"))
    if available(wallet) < threshold:
        if not passenger.low_balance_alerted:
            passenger.low_balance_alerted = True
            notifications.queue_email(
                db, user, "low_balance", "Your TapRide balance is low",
                f"<p>Hi {notifications.esc(user.full_name)},</p>"
                f"<p>Your available wallet balance is <b>Rs. {available(wallet):,.2f}</b>, "
                f"below Rs. {threshold:,.0f}. Top up before your next journey.</p>",
            )
    elif passenger.low_balance_alerted:
        passenger.low_balance_alerted = False


def snapshot(wallet: Wallet) -> dict:
    return {
        "wallet_id": wallet.id,
        "balance": float(money(wallet.balance)),
        "held_balance": float(money(wallet.held_balance)),
        "available_balance": float(available(wallet)),
        "currency": wallet.currency,
        "status": wallet.status,
        "updated_at": wallet.updated_at.isoformat() if wallet.updated_at else None,
    }
