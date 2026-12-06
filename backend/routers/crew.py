"""Conductor and driver endpoints (FR-13, FR-31, fallback hierarchy, conductor summary)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from deps import AppError, CrewCtx, current_conductor, current_driver, db_session
from models import CashTicket, CrewAssignment, Journey, Passenger, User
from routers.common import dispatch_queued_emails, email_watermark
from security import blind_index, normalise_nic, verify_password
from services import fares, journeys as journey_svc, qr, reports, wallet as wallet_svc

router = APIRouter(prefix="/api/v1", tags=["crew"])

PASS_KEY_MAX_FAILURES = 5
PASS_KEY_LOCK_MINUTES = 15


def _bus_info(db: Session, bus) -> dict:
    route = bus.route
    driver = None
    conductor = None
    today = reports.today_local()
    for assignment in db.scalars(
        select(CrewAssignment).where(CrewAssignment.bus_id == bus.id,
                                     CrewAssignment.assigned_from <= today)
    ).all():
        if assignment.assigned_to is not None and assignment.assigned_to < today:
            continue
        crew = assignment.crew
        entry = {"name": crew.user.full_name, "shift": assignment.shift_label}
        if crew.crew_role == "driver":
            driver = entry
        else:
            conductor = entry
    return {
        "bus": {"id": bus.id, "plate_number": bus.plate_number, "seat_capacity": bus.seat_capacity,
                "current_stage_id": bus.current_stage_id},
        "route": fares.route_payload(db, route) if route else None,
        "driver": driver,
        "conductor": conductor,
    }


# =================================================================== conductor


@router.get("/conductor/dashboard", tags=["conductor"])
def conductor_dashboard(ctx: CrewCtx = Depends(current_conductor), db: Session = Depends(db_session)) -> dict:
    assignment = journey_svc.active_assignment(db, ctx.crew)
    try:
        bus = journey_svc.conductor_bus(db, ctx.crew)
    except AppError as exc:
        return {"assigned": False, "message": exc.detail,
                "shift": assignment.shift_label if assignment else None}
    journey_svc.flag_stale_journeys(db)
    db.commit()
    return {
        "assigned": True,
        "shift": assignment.shift_label if assignment else None,
        **_bus_info(db, bus),
        "summary": reports.conductor_daily_summary(db, ctx.crew, bus),
        "recent": reports.conductor_recent_activity(db, ctx.crew, bus, limit=10),
    }


@router.get("/conductor/activity", tags=["conductor"])
def conductor_activity(ctx: CrewCtx = Depends(current_conductor), db: Session = Depends(db_session)) -> dict:
    bus = journey_svc.conductor_bus(db, ctx.crew)
    return {"items": reports.conductor_recent_activity(db, ctx.crew, bus, limit=100)}


class StageBody(BaseModel):
    stage_id: int


@router.put("/conductor/current-stage", tags=["conductor"])
def set_current_stage(body: StageBody, ctx: CrewCtx = Depends(current_conductor),
                      db: Session = Depends(db_session)) -> dict:
    """Mark the stage the bus is at; encoded in the dynamic Entry/Exit QR codes."""
    bus = journey_svc.conductor_bus(db, ctx.crew)
    stage = fares.stage_on_route(db, bus.route_id, body.stage_id)
    bus.current_stage_id = stage.id
    bus.current_stage_updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"current_stage_id": stage.id, "name": stage.name}


@router.get("/conductor/bus-qr/{kind}", tags=["conductor"])
def bus_qr(kind: str, ctx: CrewCtx = Depends(current_conductor), db: Session = Depends(db_session)) -> dict:
    """FR-8: time-limited dynamic Entry/Exit QR for the bus display (refresh before ``expires_at``)."""
    bus = journey_svc.conductor_bus(db, ctx.crew)
    if bus.current_stage_id is None:
        raise AppError(409, "Select the current stage first.")
    data = qr.bus_dynamic_token(bus, kind, bus.current_stage_id)
    stage = bus.current_stage
    data["stage_name"] = stage.name if stage else None
    data["plate_number"] = bus.plate_number
    return data


class AssistBody(BaseModel):
    action: str = Field(pattern="^(entry|exit)$")
    stage_id: int | None = None


class AssistQrBody(AssistBody):
    passenger_qr: str = Field(max_length=2000)


class AssistPassKeyBody(AssistBody):
    nic: str = Field(max_length=16)
    pass_key: str = Field(max_length=6)


def _process_assist(db: Session, ctx: CrewCtx, passenger: Passenger, action: str,
                    stage_id: int | None, method: str) -> dict:
    bus = journey_svc.conductor_bus(db, ctx.crew)
    stage_id = stage_id or bus.current_stage_id
    if stage_id is None:
        raise AppError(422, "Select the current stage first.")
    passenger_user = db.get(User, passenger.user_id)
    if passenger_user is None or passenger_user.status != "active":
        raise AppError(403, "This passenger account is not active.")
    if action == "entry":
        journey = journey_svc.start_journey(db, passenger, bus, stage_id, method, ctx.crew)
        outcome = None
    else:
        journey = journey_svc.open_journey_for_bus(db, passenger.id, bus)
        outcome = journey_svc.end_journey(db, journey, stage_id, method, ctx.crew)
    db.commit()
    result = {
        "action": action,
        "passenger": {"name": passenger_user.full_name},
        "journey": journey_svc.journey_payload(db, journey),
        "available_balance": wallet_svc.snapshot(
            wallet_svc.wallet_for_passenger(db, passenger.id))["available_balance"],
        "exception": None,
    }
    if outcome and outcome.exception:
        result["exception"] = {"type": outcome.exception.case_type, "message": outcome.exception.description}
    return result


@router.post("/conductor/assist/qr", tags=["conductor"])
def assist_by_qr(body: AssistQrBody, background: BackgroundTasks,
                 ctx: CrewCtx = Depends(current_conductor), db: Session = Depends(db_session)) -> dict:
    """FR-13 (UC-04): scan the passenger's wallet QR to record entry or close the journey."""
    mark = email_watermark(db)
    passenger_id = qr.consume_passenger_token(db, body.passenger_qr)
    passenger = db.get(Passenger, passenger_id)
    if passenger is None:
        raise AppError(404, "Passenger not found.")
    result = _process_assist(db, ctx, passenger, body.action, body.stage_id, "conductor_qr")
    dispatch_queued_emails(db, background, mark)
    return result


@router.post("/conductor/assist/pass-key", tags=["conductor"])
def assist_by_pass_key(body: AssistPassKeyBody, background: BackgroundTasks,
                       ctx: CrewCtx = Depends(current_conductor), db: Session = Depends(db_session)) -> dict:
    """Fallback 4: identify the passenger by NIC + personal pass key when QR is unavailable."""
    mark = email_watermark(db)
    try:
        nic = normalise_nic(body.nic)
    except ValueError as exc:
        raise AppError(422, str(exc)) from exc
    user = db.scalar(select(User).where(User.nic_hash == blind_index(nic, "nic"), User.role == "passenger"))
    generic = AppError(401, "NIC or pass key is incorrect.")
    if user is None:
        raise generic
    passenger = db.scalar(select(Passenger).where(Passenger.user_id == user.id).with_for_update())
    if passenger is None or passenger.pass_key_hash is None:
        raise AppError(409, "This passenger has not set a pass key. Use another method or cash.")
    now = datetime.now(timezone.utc)
    if passenger.pass_key_locked_until and passenger.pass_key_locked_until > now:
        raise AppError(429, "Too many failed attempts. Pass key is locked for 15 minutes.")
    if not verify_password(body.pass_key, passenger.pass_key_hash):
        passenger.pass_key_failures += 1
        if passenger.pass_key_failures >= PASS_KEY_MAX_FAILURES:
            passenger.pass_key_locked_until = now + timedelta(minutes=PASS_KEY_LOCK_MINUTES)
            passenger.pass_key_failures = 0
        db.commit()
        raise generic
    passenger.pass_key_failures = 0
    result = _process_assist(db, ctx, passenger, body.action, body.stage_id, "nic_passkey")
    dispatch_queued_emails(db, background, mark)
    return result


@router.get("/conductor/fare", tags=["conductor"])
def lookup_fare(from_stage_id: int, to_stage_id: int, ctx: CrewCtx = Depends(current_conductor),
                db: Session = Depends(db_session)) -> dict:
    bus = journey_svc.conductor_bus(db, ctx.crew)
    fare = fares.current_fare(db, bus.route_id, from_stage_id, to_stage_id)
    return {"fare": int(fare) if fare is not None else None}


class CashTicketBody(BaseModel):
    client_reference: uuid.UUID
    from_stage_id: int
    to_stage_id: int
    fare_amount: int = Field(gt=0, le=100000)
    passenger_count: int = Field(default=1, ge=1, le=100)
    note: str | None = Field(default=None, max_length=300)


@router.post("/conductor/cash-tickets", status_code=201, tags=["conductor"])
def record_cash_ticket(body: CashTicketBody, ctx: CrewCtx = Depends(current_conductor),
                       db: Session = Depends(db_session)) -> dict:
    """FR-31 (UC-06): record a manual cash ticket. Repeating the same client_reference is harmless."""
    existing = db.scalar(select(CashTicket).where(CashTicket.client_reference == body.client_reference))
    if existing is not None:
        if existing.conductor_id != ctx.crew.id:
            raise AppError(409, "Duplicate ticket reference.")
        return _ticket_payload(existing, duplicate=True)
    bus = journey_svc.conductor_bus(db, ctx.crew)
    fares.stage_on_route(db, bus.route_id, body.from_stage_id)
    fares.stage_on_route(db, bus.route_id, body.to_stage_id)
    if body.from_stage_id == body.to_stage_id:
        raise AppError(422, "From and to stage must be different.")
    table_fare = fares.current_fare(db, bus.route_id, body.from_stage_id, body.to_stage_id)
    ticket = CashTicket(
        client_reference=body.client_reference,
        bus_id=bus.id,
        route_id=bus.route_id,
        conductor_id=ctx.crew.id,
        from_stage_id=body.from_stage_id,
        to_stage_id=body.to_stage_id,
        fare_amount=wallet_svc.money(body.fare_amount),
        passenger_count=body.passenger_count,
        table_fare_amount=table_fare,
        note=(body.note or "").strip() or None,
        issued_at=datetime.now(timezone.utc),
    )
    db.add(ticket)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(CashTicket).where(CashTicket.client_reference == body.client_reference))
        if existing is None:
            raise
        return _ticket_payload(existing, duplicate=True)
    return _ticket_payload(ticket)


def _ticket_payload(t: CashTicket, duplicate: bool = False) -> dict:
    return {
        "id": t.id,
        "client_reference": str(t.client_reference),
        "from_stage": t.from_stage.name,
        "to_stage": t.to_stage.name,
        "fare_amount": int(t.fare_amount),
        "passenger_count": t.passenger_count,
        "total": int(t.fare_amount) * t.passenger_count,
        "table_fare_amount": int(t.table_fare_amount) if t.table_fare_amount is not None else None,
        "issued_at": t.issued_at.isoformat(),
        "duplicate": duplicate,
    }


@router.get("/conductor/open-journeys", tags=["conductor"])
def open_journeys(ctx: CrewCtx = Depends(current_conductor), db: Session = Depends(db_session)) -> dict:
    bus = journey_svc.conductor_bus(db, ctx.crew)
    rows = db.scalars(select(Journey).where(Journey.bus_id == bus.id,
                                            Journey.status.in_(journey_svc.OPEN_STATES))
                      .order_by(Journey.entry_time)).all()
    return {"items": [{**journey_svc.journey_payload(db, j),
                       "passenger": j.passenger.user.full_name} for j in rows]}


# =================================================================== driver


@router.get("/driver/dashboard", tags=["driver"])
def driver_dashboard(ctx: CrewCtx = Depends(current_driver), db: Session = Depends(db_session)) -> dict:
    """Driver: view assigned bus and trip information."""
    today = reports.today_local()
    assignments = db.scalars(
        select(CrewAssignment).where(CrewAssignment.crew_id == ctx.crew.id,
                                     (CrewAssignment.assigned_to.is_(None)) | (CrewAssignment.assigned_to >= today))
        .order_by(CrewAssignment.assigned_from)
    ).all()
    current = journey_svc.active_assignment(db, ctx.crew)
    info = _bus_info(db, current.bus) if current else None
    return {
        "license_number": ctx.crew.license_number,
        "current": ({**info, "shift": current.shift_label, "assigned_from": current.assigned_from.isoformat(),
                     "assigned_to": current.assigned_to.isoformat() if current.assigned_to else None}
                    if current and info else None),
        "upcoming": [{
            "bus": a.bus.plate_number,
            "route": a.bus.route.route_code if a.bus.route else None,
            "assigned_from": a.assigned_from.isoformat(),
            "assigned_to": a.assigned_to.isoformat() if a.assigned_to else None,
            "shift": a.shift_label,
        } for a in assignments],
    }

