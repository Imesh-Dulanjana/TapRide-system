"""Bus owner endpoints (FR-20 to FR-25, UC-05, TAP-84 dashboard)."""

from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from deps import AppError, OwnerCtx, approved_owner, current_owner, db_session
from models import Bus, CrewAssignment, CrewMember, Journey, Route
from security import decrypt_pii, generate_temporary_password, hash_password, mask_mobile
from services import accounts, audit, fares, qr, reports

router = APIRouter(prefix="/api/v1/owner", tags=["owner"])


# ------------------------------------------------------------------ dashboard (TAP-84)


@router.get("/dashboard/summary")
def dashboard_summary(ctx: OwnerCtx = Depends(current_owner), db: Session = Depends(db_session)) -> dict:
    return reports.owner_dashboard_summary(db, ctx.user, ctx.owner)


@router.get("/dashboard/revenue")
def dashboard_revenue(ctx: OwnerCtx = Depends(current_owner), db: Session = Depends(db_session)) -> dict:
    return reports.owner_dashboard_revenue(db, ctx.owner)


@router.get("/dashboard/active-buses")
def dashboard_active_buses(ctx: OwnerCtx = Depends(current_owner), db: Session = Depends(db_session)) -> dict:
    return reports.owner_active_buses(db, ctx.owner)


# ------------------------------------------------------------------ fleet


PLATE_RE = re.compile(r"^[A-Z]{2,3}-?\d{4}$|^\d{2,3}-\d{4}$")


def _bus_payload(db: Session, bus: Bus) -> dict:
    today = reports.today_local()
    crew = []
    for a in db.scalars(select(CrewAssignment).where(CrewAssignment.bus_id == bus.id)).all():
        if a.assigned_to is not None and a.assigned_to < today:
            continue
        crew.append({"assignment_id": a.id, "crew_id": a.crew_id, "name": a.crew.user.full_name,
                     "role": a.crew.crew_role, "assigned_from": a.assigned_from.isoformat(),
                     "assigned_to": a.assigned_to.isoformat() if a.assigned_to else None,
                     "shift": a.shift_label})
    return {
        "id": bus.id,
        "plate_number": bus.plate_number,
        "chassis_number": bus.chassis_number,
        "seat_capacity": bus.seat_capacity,
        "status": bus.status,
        "review_note": bus.review_note,
        "route": ({"id": bus.route.id, "route_code": bus.route.route_code, "name": bus.route.name}
                  if bus.route else None),
        "crew": crew,
        "created_at": bus.created_at.isoformat() if bus.created_at else None,
    }


def _owned_bus(db: Session, ctx: OwnerCtx, bus_id: int) -> Bus:
    bus = db.get(Bus, bus_id)
    if bus is None or bus.owner_id != ctx.owner.id:
        raise AppError(404, "Bus not found in your fleet.")
    return bus


@router.get("/buses")
def list_buses(ctx: OwnerCtx = Depends(current_owner), db: Session = Depends(db_session)) -> dict:
    """FR-21: fleet view with status and assignment details."""
    buses = db.scalars(select(Bus).where(Bus.owner_id == ctx.owner.id).order_by(Bus.plate_number)).all()
    return {"items": [_bus_payload(db, b) for b in buses]}


class BusBody(BaseModel):
    plate_number: str = Field(max_length=12)
    chassis_number: str = Field(min_length=5, max_length=30)
    route_id: int
    seat_capacity: int = Field(ge=10, le=100)


@router.post("/buses", status_code=201)
def register_bus(body: BusBody, ctx: OwnerCtx = Depends(approved_owner), db: Session = Depends(db_session)) -> dict:
    """FR-20: register a bus; it becomes usable after admin approval."""
    plate = body.plate_number.strip().upper().replace(" ", "-")
    if not PLATE_RE.match(plate):
        raise AppError(422, "Enter a valid number plate, e.g. NB-4521.")
    chassis = re.sub(r"\s", "", body.chassis_number).upper()
    if db.scalar(select(Bus.id).where(Bus.plate_number == plate)):
        raise AppError(409, "A bus with this number plate is already registered.")
    if db.scalar(select(Bus.id).where(Bus.chassis_number == chassis)):
        raise AppError(409, "A bus with this chassis number is already registered.")
    fares.get_route(db, body.route_id, active_only=True)
    bus = Bus(owner_id=ctx.owner.id, plate_number=plate, chassis_number=chassis,
              route_id=body.route_id, seat_capacity=body.seat_capacity, status="pending")
    db.add(bus)
    db.flush()
    audit.record(db, ctx.user, "bus.registered", "bus", bus.id, category="fleet",
                 details=f"{plate} registered by {ctx.owner.business_name}; awaiting approval")
    db.commit()
    return _bus_payload(db, bus)


class BusUpdate(BaseModel):
    route_id: int | None = None
    seat_capacity: int | None = Field(default=None, ge=10, le=100)
    active: bool | None = None


@router.patch("/buses/{bus_id}")
def update_bus(bus_id: int, body: BusUpdate, ctx: OwnerCtx = Depends(approved_owner),
               db: Session = Depends(db_session)) -> dict:
    bus = _owned_bus(db, ctx, bus_id)
    before = {"route_id": bus.route_id, "seat_capacity": bus.seat_capacity, "status": bus.status}
    if body.route_id is not None and body.route_id != bus.route_id:
        fares.get_route(db, body.route_id, active_only=True)
        open_count = db.scalar(select(func.count(Journey.id)).where(
            Journey.bus_id == bus.id, Journey.status.in_(("initiated", "in_progress"))))
        if open_count:
            raise AppError(409, "Close the open journeys on this bus before changing its route.")
        bus.route_id = body.route_id
        bus.current_stage_id = None
    if body.seat_capacity is not None:
        bus.seat_capacity = body.seat_capacity
    if body.active is not None:
        if bus.status in {"pending", "rejected", "suspended"}:
            raise AppError(409, f"A {bus.status} bus cannot be switched on or off by the owner.")
        bus.status = "active" if body.active else "inactive"
    audit.record(db, ctx.user, "bus.updated", "bus", bus.id, category="fleet",
                 details=f"{bus.plate_number} updated", before=before,
                 after={"route_id": bus.route_id, "seat_capacity": bus.seat_capacity, "status": bus.status})
    db.commit()
    return _bus_payload(db, bus)


@router.get("/buses/{bus_id}/static-qr/{kind}.svg")
def static_qr(bus_id: int, kind: str, ctx: OwnerCtx = Depends(approved_owner),
              db: Session = Depends(db_session)) -> Response:
    """FR-32: printable static Entry/Exit QR for display inside the bus."""
    bus = _owned_bus(db, ctx, bus_id)
    if bus.status != "active":
        raise AppError(409, "Static QR codes are available once the bus is approved.")
    svg = qr.render_svg(qr.bus_static_token(bus, kind))
    return Response(content=svg, media_type="image/svg+xml",
                    headers={"Cache-Control": "no-store"})


@router.post("/buses/{bus_id}/static-qr/regenerate")
def regenerate_static_qr(bus_id: int, ctx: OwnerCtx = Depends(approved_owner),
                         db: Session = Depends(db_session)) -> dict:
    """Invalidate previously printed codes (e.g. a sticker was copied or damaged)."""
    bus = _owned_bus(db, ctx, bus_id)
    bus.static_qr_version += 1
    audit.record(db, ctx.user, "bus.static_qr_regenerated", "bus", bus.id, category="fleet",
                 details=f"{bus.plate_number} printed QR codes replaced (v{bus.static_qr_version})")
    db.commit()
    return {"static_qr_version": bus.static_qr_version}


# ------------------------------------------------------------------ crew


def _crew_payload(db: Session, crew: CrewMember) -> dict:
    user = crew.user
    today = reports.today_local()
    current = [a for a in db.scalars(select(CrewAssignment).where(CrewAssignment.crew_id == crew.id)).all()
               if a.assigned_to is None or a.assigned_to >= today]
    return {
        "id": crew.id,
        "user_id": user.id,
        "full_name": user.full_name,
        "mobile": mask_mobile(decrypt_pii(user.mobile_enc)),
        "role": crew.crew_role,
        "license_number": crew.license_number,
        "status": user.status,
        "must_change_password": user.must_change_password,
        "assignments": [{"id": a.id, "bus_id": a.bus_id, "plate_number": a.bus.plate_number,
                         "assigned_from": a.assigned_from.isoformat(),
                         "assigned_to": a.assigned_to.isoformat() if a.assigned_to else None,
                         "shift": a.shift_label} for a in current],
    }


@router.get("/crew")
def list_crew(ctx: OwnerCtx = Depends(current_owner), db: Session = Depends(db_session)) -> dict:
    rows = db.scalars(select(CrewMember).where(CrewMember.owner_id == ctx.owner.id).order_by(CrewMember.id)).all()
    return {"items": [_crew_payload(db, c) for c in rows]}


class CrewBody(BaseModel):
    full_name: str = Field(max_length=120)
    mobile: str = Field(max_length=20)
    nic: str = Field(max_length=16)
    role: str = Field(pattern="^(conductor|driver)$")
    license_number: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254)


@router.post("/crew", status_code=201)
def create_crew(body: CrewBody, ctx: OwnerCtx = Depends(approved_owner), db: Session = Depends(db_session)) -> dict:
    """FR-22: create a conductor/driver account with a one-time temporary password."""
    license_number = (body.license_number or "").strip().upper() or None
    if body.role == "driver" and not license_number:
        raise AppError(422, "A driving licence number is required for drivers.")
    temp_password = generate_temporary_password()
    user = accounts.build_user(db, role=body.role, full_name=body.full_name, mobile=body.mobile,
                               nic=body.nic, email=body.email, password=temp_password,
                               status="active", must_change_password=True)
    crew = CrewMember(user_id=user.id, owner_id=ctx.owner.id, crew_role=body.role,
                      license_number=license_number)
    db.add(crew)
    db.flush()
    audit.record(db, ctx.user, "crew.created", "crew_member", crew.id, category="fleet",
                 details=f"{body.role} {user.full_name} created by {ctx.owner.business_name}")
    db.commit()
    return {**_crew_payload(db, crew), "temporary_password": temp_password}


@router.post("/crew/{crew_id}/reset-password")
def reset_crew_password(crew_id: int, ctx: OwnerCtx = Depends(approved_owner),
                        db: Session = Depends(db_session)) -> dict:
    crew = db.get(CrewMember, crew_id)
    if crew is None or crew.owner_id != ctx.owner.id:
        raise AppError(404, "Crew member not found.")
    temp = generate_temporary_password()
    crew.user.password_hash = hash_password(temp)
    crew.user.must_change_password = True
    crew.user.token_version += 1
    audit.record(db, ctx.user, "crew.password_reset", "user", crew.user_id, category="security",
                 details=f"Temporary password issued to {crew.user.full_name}")
    db.commit()
    return {"temporary_password": temp}


class AssignmentBody(BaseModel):
    crew_id: int
    bus_id: int
    assigned_from: date
    assigned_to: date | None = None
    shift_label: str | None = Field(default=None, max_length=60)


@router.post("/assignments", status_code=201)
def assign_crew(body: AssignmentBody, ctx: OwnerCtx = Depends(approved_owner),
                db: Session = Depends(db_session)) -> dict:
    """FR-23: assign a conductor or driver to a bus for a date range / named trip."""
    crew = db.get(CrewMember, body.crew_id)
    if crew is None or crew.owner_id != ctx.owner.id:
        raise AppError(404, "Crew member not found.")
    bus = _owned_bus(db, ctx, body.bus_id)
    if bus.status in {"rejected", "suspended"}:
        raise AppError(409, f"Cannot assign crew to a {bus.status} bus.")
    if body.assigned_to is not None and body.assigned_to < body.assigned_from:
        raise AppError(422, "The end date must be on or after the start date.")
    far = date(9999, 12, 31)
    new_end = body.assigned_to or far
    for other in db.scalars(select(CrewAssignment).where(CrewAssignment.crew_id == crew.id)).all():
        other_end = other.assigned_to or far
        if other.assigned_from <= new_end and body.assigned_from <= other_end:
            raise AppError(409, f"{crew.user.full_name} is already assigned to {other.bus.plate_number} "
                                "in that period. End that assignment first.")
    if crew.crew_role == "conductor":
        for other in db.scalars(select(CrewAssignment).where(CrewAssignment.bus_id == bus.id)).all():
            if other.crew.crew_role != "conductor":
                continue
            other_end = other.assigned_to or far
            if other.assigned_from <= new_end and body.assigned_from <= other_end:
                raise AppError(409, f"{bus.plate_number} already has conductor {other.crew.user.full_name} "
                                    "in that period.")
    a = CrewAssignment(crew_id=crew.id, bus_id=bus.id, assigned_from=body.assigned_from,
                       assigned_to=body.assigned_to, shift_label=(body.shift_label or "").strip() or None,
                       assigned_by=ctx.user.id)
    db.add(a)
    db.flush()
    audit.record(db, ctx.user, "crew.assigned", "crew_assignment", a.id, category="fleet",
                 details=f"{crew.user.full_name} ({crew.crew_role}) -> {bus.plate_number} from {body.assigned_from}")
    db.commit()
    return {"id": a.id}


class EndAssignment(BaseModel):
    end_date: date


@router.post("/assignments/{assignment_id}/end")
def end_assignment(assignment_id: int, body: EndAssignment, ctx: OwnerCtx = Depends(approved_owner),
                   db: Session = Depends(db_session)) -> dict:
    a = db.get(CrewAssignment, assignment_id)
    if a is None or a.bus.owner_id != ctx.owner.id:
        raise AppError(404, "Assignment not found.")
    if body.end_date < a.assigned_from:
        db.delete(a)
        action = "removed"
    else:
        a.assigned_to = body.end_date
        action = "ended"
    audit.record(db, ctx.user, f"crew.assignment_{action}", "crew_assignment", assignment_id,
                 category="fleet", details=f"Assignment {action} ({body.end_date})")
    db.commit()
    return {"status": action}


# ------------------------------------------------------------------ reports


REPORT_COLUMNS = ["type", "reference", "occurred_at", "bus", "route", "from", "to", "passengers",
                  "amount", "held", "status"]


@router.get("/reports/transactions")
def transaction_report(
    date_from: date | None = None,
    date_to: date | None = None,
    bus_id: int | None = None,
    format: str = Query("json", pattern="^(json|csv)$"),
    ctx: OwnerCtx = Depends(current_owner),
    db: Session = Depends(db_session),
):
    """FR-24: journeys, fares, open journeys and cash tickets (web table + CSV)."""
    data = reports.owner_transactions(db, ctx.owner, date_from, date_to, bus_id)
    if format == "csv":
        csv_text = reports.rows_to_csv(data["rows"], REPORT_COLUMNS)
        filename = f"tapride-transactions-{data['date_from']}-{data['date_to']}.csv"
        return Response(content=csv_text, media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    return data


@router.get("/reports/settlement")
def settlement_summary(
    period: str = Query("monthly", pattern="^(weekly|monthly)$"),
    anchor: date | None = None,
    bus_id: int | None = None,
    ctx: OwnerCtx = Depends(current_owner),
    db: Session = Depends(db_session),
) -> dict:
    """FR-25: weekly/monthly settlement summary per bus."""
    return reports.owner_settlement_summary(db, ctx.owner, period, anchor, bus_id)


@router.get("/routes")
def routes_for_registration(ctx: OwnerCtx = Depends(current_owner), db: Session = Depends(db_session)) -> dict:
    rows = db.scalars(select(Route).where(Route.status == "active").order_by(Route.route_code)).all()
    return {"items": [{"id": r.id, "route_code": r.route_code, "name": r.name} for r in rows]}

