"""Journey lifecycle (FR-9 to FR-14, FR-33) in the online-only model.

States: ``initiated`` -> ``in_progress`` -> ``completed``; any open journey
can move to ``exception`` for administrator review. The offline-only
``pending_sync`` state was removed by the updated specification.

Online-only rules (agreed change to the SRS offline flow):
* Entry and exit are processed only when the server confirms them; nothing
  is queued on the device.
* If an exit cannot be recorded (no connectivity, missed scan), the journey
  stays ``in_progress`` with its hold. The conductor can close it with an
  assisted scan or NIC/pass key. After ``openJourneyTimeoutHours`` it becomes
  an ``exception`` (case ``missed_exit``) and the hold stays until an admin
  either charges a fare for a chosen exit stage or releases the hold. No fare
  is charged automatically.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from deps import AppError
from models import (
    Bus,
    CrewAssignment,
    CrewMember,
    ExceptionCase,
    Journey,
    Passenger,
    Receipt,
    RouteStage,
    User,
    Wallet,
)
from services import audit, fares, notifications, settings_store, wallet as wallet_svc
from services.wallet import money

OPEN_STATES = ("initiated", "in_progress")


# ----------------------------------------------------------------- crew/bus


def active_assignment(db: Session, crew: CrewMember, on: date | None = None) -> CrewAssignment | None:
    on = on or datetime.now(timezone.utc).date()
    return db.scalar(
        select(CrewAssignment)
        .where(
            CrewAssignment.crew_id == crew.id,
            CrewAssignment.assigned_from <= on,
            or_(CrewAssignment.assigned_to.is_(None), CrewAssignment.assigned_to >= on),
        )
        .order_by(CrewAssignment.assigned_from.desc(), CrewAssignment.id.desc())
    )


def conductor_bus(db: Session, crew: CrewMember) -> Bus:
    assignment = active_assignment(db, crew)
    if assignment is None:
        raise AppError(409, "You are not assigned to a bus today. Ask the bus owner to assign you.")
    bus = db.get(Bus, assignment.bus_id)
    if bus is None or bus.status != "active":
        raise AppError(409, "Your assigned bus is not approved for TapRide operations.")
    if bus.route_id is None:
        raise AppError(409, "Your assigned bus has no route. Ask the bus owner to set one.")
    return bus


# ----------------------------------------------------------------- helpers


def _open_journey(db: Session, passenger_id: int, *, lock: bool = True) -> Journey | None:
    stmt = select(Journey).where(
        Journey.passenger_id == passenger_id, Journey.status.in_(OPEN_STATES)
    )
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _timeout_hours(db: Session) -> int:
    return int(settings_store.get(db, "operational.openJourneyTimeoutHours"))


def flag_stale_journeys(db: Session, *, passenger_id: int | None = None) -> int:
    """Move open journeys older than the timeout to ``exception`` (missed exit)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=_timeout_hours(db))
    stmt = (
        select(Journey)
        .where(Journey.status.in_(OPEN_STATES), Journey.entry_time < cutoff)
        .with_for_update(skip_locked=True)
    )
    if passenger_id is not None:
        stmt = stmt.where(Journey.passenger_id == passenger_id)
    count = 0
    for journey in db.scalars(stmt).all():
        _to_exception(
            db, journey, "missed_exit",
            f"No exit was recorded within {_timeout_hours(db)} hours of boarding.",
        )
        count += 1
    return count


def _to_exception(
    db: Session, journey: Journey, case_type: str, reason: str, raised_by: User | None = None
) -> ExceptionCase:
    journey.status = "exception"
    journey.exception_reason = reason
    case = ExceptionCase(
        case_type=case_type,
        journey_id=journey.id,
        raised_by=raised_by.id if raised_by else None,
        description=reason,
        status="open",
    )
    db.add(case)
    db.flush()
    return case


def _stage_name(db: Session, stage_id: int | None) -> str | None:
    if stage_id is None:
        return None
    stage = db.get(RouteStage, stage_id)
    return stage.name if stage else None


# ----------------------------------------------------------------- entry


def start_journey(
    db: Session,
    passenger: Passenger,
    bus: Bus,
    stage_id: int | None,
    method: str,
    conductor: CrewMember | None = None,
) -> Journey:
    """FR-9/FR-10: validate, open the journey and place the maximum-fare hold."""
    if bus.status != "active":
        raise AppError(409, "This bus is not approved for TapRide payments.")
    if bus.route_id is None:
        raise AppError(409, "This bus has no route assigned. Pay the conductor in cash.")
    route = fares.get_route(db, bus.route_id, active_only=True)
    if stage_id is None:
        raise AppError(422, "Select the stage where you boarded.")
    fares.stage_on_route(db, route.id, stage_id)

    flag_stale_journeys(db, passenger_id=passenger.id)
    existing = _open_journey(db, passenger.id)
    if existing is not None:
        if existing.bus_id == bus.id:
            raise AppError(409, "You already have an active journey on this bus. Scan the Exit QR when you get off.")
        plate = existing.bus.plate_number if existing.bus else "another bus"
        raise AppError(
            409,
            f"You have an open journey on {plate}. Scan that bus's Exit QR or ask its conductor to close it.",
        )

    hold_amount = fares.max_fare(db, route)
    if hold_amount is None:
        raise AppError(409, "Fares are not configured for this route yet. Pay the conductor in cash.")

    wallet = wallet_svc.wallet_for_passenger(db, passenger.id, lock=True)
    journey = Journey(
        passenger_id=passenger.id,
        wallet_id=wallet.id,
        bus_id=bus.id,
        route_id=route.id,
        entry_stage_id=stage_id,
        entry_method=method,
        entry_conductor_id=conductor.id if conductor else None,
        hold_amount=hold_amount,
        status="initiated",
        entry_time=datetime.now(timezone.utc),
    )
    db.add(journey)
    db.flush()
    wallet_svc.place_hold(db, wallet, journey.id, hold_amount)
    journey.status = "in_progress"
    db.flush()
    return journey


# ----------------------------------------------------------------- exit


class ExitOutcome:
    def __init__(self, journey: Journey, exception: ExceptionCase | None = None) -> None:
        self.journey = journey
        self.exception = exception


def end_journey(
    db: Session,
    journey: Journey,
    exit_stage_id: int | None,
    method: str,
    conductor: CrewMember | None = None,
) -> ExitOutcome:
    """FR-11/FR-12: price, settle, release the remainder and issue a receipt.

    ``journey`` must have been loaded with ``FOR UPDATE``.
    """
    if journey.status not in OPEN_STATES:
        raise AppError(409, "This journey is already closed.")
    if exit_stage_id is None:
        raise AppError(422, "Select the stage where you got off.")
    fares.stage_on_route(db, journey.route_id, exit_stage_id)

    journey.exit_stage_id = exit_stage_id
    journey.exit_method = method
    journey.exit_conductor_id = conductor.id if conductor else None
    journey.exit_time = datetime.now(timezone.utc)

    if exit_stage_id == journey.entry_stage_id:
        case = _to_exception(
            db, journey, "same_stage_exit",
            "Exit was scanned at the boarding stage. The hold is kept until an administrator reviews it.",
        )
        return ExitOutcome(journey, case)

    fare = fares.fare_at(db, journey.route_id, journey.entry_stage_id, exit_stage_id, journey.entry_time)
    if fare is None:
        case = _to_exception(
            db, journey, "fare_unavailable",
            f"No fare is configured from {_stage_name(db, journey.entry_stage_id)} "
            f"to {_stage_name(db, exit_stage_id)}. The hold is kept for administrator review.",
        )
        return ExitOutcome(journey, case)

    wallet = wallet_svc.lock_wallet(db, journey.wallet_id)
    try:
        with db.begin_nested():
            settle(db, journey, wallet, fare)
    except AppError as exc:
        if exc.status_code != 402:
            raise
        case = _to_exception(
            db, journey, "fare_unavailable",
            f"The fare (Rs. {fare:,.0f}) exceeds the held amount and available balance.",
        )
        return ExitOutcome(journey, case)
    return ExitOutcome(journey)


def settle(db: Session, journey: Journey, wallet: Wallet, fare: Decimal) -> Receipt:
    """Capture the fare, complete the journey, issue receipt and email."""
    route = journey.route
    description = (
        f"{route.route_code} · {_stage_name(db, journey.entry_stage_id)} → "
        f"{_stage_name(db, journey.exit_stage_id)}"
    )
    charged, released = wallet_svc.capture_fare(db, wallet, journey.id, fare, description)
    journey.fare_amount = charged
    journey.status = "completed"
    journey.exception_reason = None
    receipt = Receipt(
        receipt_number=f"TR-{journey.entry_time:%Y%m%d}-{journey.id:06d}",
        journey_id=journey.id,
        fare_amount=charged,
        hold_amount=money(journey.hold_amount),
        released_amount=released,
        balance_after=money(wallet.balance),
        issued_at=datetime.now(timezone.utc),
    )
    db.add(receipt)
    db.flush()

    passenger = db.get(Passenger, journey.passenger_id)
    user = db.get(User, passenger.user_id) if passenger else None
    if user is not None:
        notifications.queue_email(
            db, user, "receipt", f"TapRide receipt {receipt.receipt_number}",
            _receipt_html(db, journey, receipt),
        )
        wallet_svc.check_low_balance(db, wallet, passenger, user)
    return receipt


def _receipt_html(db: Session, journey: Journey, receipt: Receipt) -> str:
    e = notifications.esc
    bus = journey.bus
    rows = [
        ("Receipt", receipt.receipt_number),
        ("Bus", bus.plate_number if bus else "-"),
        ("Route", f"{journey.route.route_code} {journey.route.name}"),
        ("From", _stage_name(db, journey.entry_stage_id)),
        ("To", _stage_name(db, journey.exit_stage_id)),
        ("Boarded", f"{journey.entry_time:%Y-%m-%d %H:%M} UTC"),
        ("Fare charged", f"Rs. {receipt.fare_amount:,.2f}"),
        ("Hold released", f"Rs. {receipt.released_amount:,.2f}"),
        ("Wallet balance", f"Rs. {receipt.balance_after:,.2f}"),
    ]
    body = "".join(f"<tr><td style='padding:4px 12px 4px 0;color:#6b7280'>{e(k)}</td><td><b>{e(v)}</b></td></tr>" for k, v in rows)
    return f"<p>Thank you for travelling with TapRide.</p><table>{body}</table>"


# ----------------------------------------------------------------- lookups


def open_journey_for_bus(db: Session, passenger_id: int, bus: Bus) -> Journey:
    flag_stale_journeys(db, passenger_id=passenger_id)
    journey = _open_journey(db, passenger_id)
    if journey is None:
        raise AppError(404, "No active journey found. Scan the Entry QR when you board.")
    if journey.bus_id != bus.id:
        plate = journey.bus.plate_number if journey.bus else "another bus"
        raise AppError(409, f"Your active journey is on {plate}. Scan that bus's Exit QR.")
    return journey


def journey_payload(db: Session, journey: Journey) -> dict:
    bus = journey.bus
    route = journey.route
    receipt = journey.receipt
    return {
        "id": journey.id,
        "reference": str(journey.reference),
        "status": journey.status,
        "bus": {"id": bus.id, "plate_number": bus.plate_number} if bus else None,
        "route": {"id": route.id, "route_code": route.route_code, "name": route.name},
        "entry_stage": {"id": journey.entry_stage_id, "name": _stage_name(db, journey.entry_stage_id)},
        "exit_stage": (
            {"id": journey.exit_stage_id, "name": _stage_name(db, journey.exit_stage_id)}
            if journey.exit_stage_id else None
        ),
        "entry_method": journey.entry_method,
        "exit_method": journey.exit_method,
        "entry_time": journey.entry_time.isoformat(),
        "exit_time": journey.exit_time.isoformat() if journey.exit_time else None,
        "hold_amount": float(journey.hold_amount),
        "fare_amount": float(journey.fare_amount) if journey.fare_amount is not None else None,
        "exception_reason": journey.exception_reason,
        "receipt_number": receipt.receipt_number if receipt else None,
    }


def receipt_payload(db: Session, journey: Journey) -> dict:
    receipt = journey.receipt
    if receipt is None:
        raise AppError(404, "A receipt is issued once the journey is completed.")
    data = journey_payload(db, journey)
    data["receipt"] = {
        "receipt_number": receipt.receipt_number,
        "issued_at": receipt.issued_at.isoformat(),
        "fare_amount": float(receipt.fare_amount),
        "hold_amount": float(receipt.hold_amount),
        "released_amount": float(receipt.released_amount),
        "balance_after": float(receipt.balance_after),
    }
    return data


# ----------------------------------------------------------------- exceptions


def raise_dispute(db: Session, user: User, passenger: Passenger, journey_id: int, description: str) -> ExceptionCase:
    journey = db.scalar(select(Journey).where(Journey.id == journey_id).with_for_update())
    if journey is None or journey.passenger_id != passenger.id:
        raise AppError(404, "Journey not found.")
    if journey.status != "completed" or not journey.fare_amount:
        raise AppError(409, "Only completed, charged journeys can be disputed.")
    description = description.strip()
    if not (10 <= len(description) <= 1000):
        raise AppError(422, "Describe the problem in 10 to 1000 characters.")
    existing = db.scalar(
        select(ExceptionCase).where(
            ExceptionCase.journey_id == journey.id,
            ExceptionCase.case_type == "fare_dispute",
        )
    )
    if existing is not None:
        if existing.status == "open":
            raise AppError(409, "A dispute for this journey is already under review.")
        raise AppError(409, "A dispute for this journey has already been reviewed.")
    case = ExceptionCase(case_type="fare_dispute", journey_id=journey.id, raised_by=user.id,
                         description=description, status="open")
    db.add(case)
    db.flush()
    return case


def resolve_exception(
    db: Session,
    admin: User,
    case_id: int,
    action: str,
    *,
    exit_stage_id: int | None = None,
    fare_amount: int | None = None,
    refund_amount: int | None = None,
    note: str,
) -> ExceptionCase:
    note = (note or "").strip()
    if len(note) < 3:
        raise AppError(422, "Add a short resolution note for the audit trail.")
    case = db.scalar(select(ExceptionCase).where(ExceptionCase.id == case_id).with_for_update())
    if case is None:
        raise AppError(404, "Exception case not found.")
    if case.status != "open":
        raise AppError(409, "This case has already been closed.")
    journey = db.scalar(select(Journey).where(Journey.id == case.journey_id).with_for_update())
    if journey.archived_at is not None:
        raise AppError(409, "Archived journeys are read-only.")
    wallet = wallet_svc.lock_wallet(db, journey.wallet_id)
    before = {"journey_status": journey.status, "fare": journey.fare_amount}

    if case.case_type == "fare_dispute":
        if action == "refund":
            if refund_amount is None or refund_amount <= 0 or money(refund_amount) > money(journey.fare_amount or 0):
                raise AppError(422, "Refund must be between Rs. 1 and the fare charged.")
            wallet_svc.credit(db, wallet, money(refund_amount), "refund", journey_id=journey.id,
                              description=f"Fare dispute refund (case #{case.id})")
            case.refund_amount = money(refund_amount)
            case.status = "resolved"
        elif action == "reject":
            case.status = "rejected"
        else:
            raise AppError(422, "Fare disputes can be resolved with 'refund' or 'reject'.")
    else:
        if journey.status != "exception":
            raise AppError(409, "The journey is not awaiting review.")
        if action == "charge":
            if exit_stage_id is None:
                raise AppError(422, "Choose the exit stage to charge.")
            fares.stage_on_route(db, journey.route_id, exit_stage_id, active_only=False)
            journey.exit_stage_id = exit_stage_id
            journey.exit_time = journey.exit_time or datetime.now(timezone.utc)
            if fare_amount is not None:
                if fare_amount <= 0:
                    raise AppError(422, "Fare must be a positive whole number.")
                fare = money(fare_amount)
            else:
                fare = fares.fare_at(db, journey.route_id, journey.entry_stage_id, exit_stage_id, journey.entry_time)
                if fare is None:
                    raise AppError(422, "No fare exists for that stage pair; enter the fare amount.")
            settle(db, journey, wallet, fare)
            case.status = "resolved"
        elif action == "release":
            wallet_svc.release_hold(db, wallet, journey.id,
                                    f"Hold released by administrator (case #{case.id})")
            journey.status = "completed"
            journey.fare_amount = money(0)
            journey.exit_time = journey.exit_time or datetime.now(timezone.utc)
            case.status = "resolved"
        else:
            raise AppError(422, "Open-journey exceptions can be resolved with 'charge' or 'release'.")

    case.resolution = action
    case.resolution_note = note
    case.resolved_by = admin.id
    case.resolved_at = datetime.now(timezone.utc)
    audit.record(
        db, admin, f"exception.{action}", "exception_case", case.id, category="exceptions",
        details=f"{case.case_type} on journey #{journey.id}: {action}. {note}",
        before=before,
        after={"journey_status": journey.status, "fare": journey.fare_amount,
               "refund": case.refund_amount},
    )
    return case


def archive_old_journeys(db: Session, days: int = 90) -> int:
    """SRS 3.1.8: completed journeys are archived (read-only) after 90 days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.scalars(
        select(Journey).where(
            and_(Journey.status == "completed", Journey.archived_at.is_(None),
                 Journey.exit_time < cutoff)
        )
    ).all()
    now = datetime.now(timezone.utc)
    for journey in rows:
        journey.archived_at = now
    return len(rows)
