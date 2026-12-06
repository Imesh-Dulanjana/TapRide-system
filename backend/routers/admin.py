"""Administrator endpoints (FR-26 to FR-30, FR-33, TAP-92, TAP-98)."""

from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from deps import AppError, current_admin, db_session
from models import (
    AuditLog,
    Bus,
    BusOwner,
    CashTicket,
    EmailNotification,
    ExceptionCase,
    Journey,
    Route,
    RouteStage,
    StageFare,
    User,
)
from routers.common import dispatch_queued_emails, email_watermark
from security import (
    blind_index,
    decrypt_pii,
    generate_temporary_password,
    hash_password,
    mask_mobile,
    mask_nic,
    normalise_mobile,
    normalise_nic,
)
from services import (
    audit,
    fares,
    journeys as journey_svc,
    notifications,
    reports,
    settings_store,
    settlements,
    wallet as wallet_svc,
)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


# ------------------------------------------------------------------ oversight (FR-30)


@router.get("/oversight")
def oversight(date_from: date | None = None, date_to: date | None = None,
              admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    return reports.admin_oversight(db, date_from, date_to)


@router.get("/transactions")
def transactions(page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
                 type: str | None = Query(None, pattern="^(topup|fare|hold|hold_release|refund|adjustment)$"),
                 date_from: date | None = None, date_to: date | None = None,
                 admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    return reports.admin_transactions(db, page, page_size, type, date_from, date_to)


# ------------------------------------------------------------------ operator & bus approval (FR-26)


class ReviewBody(BaseModel):
    decision: str = Field(pattern="^(approve|reject|suspend|reinstate)$")
    note: str | None = Field(default=None, max_length=500)


def _owner_payload(db: Session, o: BusOwner) -> dict:
    u = o.user
    return {
        "id": o.id,
        "business_name": o.business_name,
        "brn": o.brn,
        "status": o.status,
        "review_note": o.review_note,
        "owner_name": u.full_name,
        "email": u.email,
        "mobile": mask_mobile(decrypt_pii(u.mobile_enc)),
        "nic": mask_nic(decrypt_pii(u.nic_enc)),
        "account_status": u.status,
        "bus_count": db.scalar(select(func.count(Bus.id)).where(Bus.owner_id == o.id)) or 0,
        "created_at": o.created_at.isoformat(),
    }


@router.get("/owners")
def list_owners(status: str | None = None, admin: User = Depends(current_admin),
                db: Session = Depends(db_session)) -> dict:
    stmt = select(BusOwner).order_by(BusOwner.created_at.desc())
    if status:
        stmt = stmt.where(BusOwner.status == status)
    return {"items": [_owner_payload(db, o) for o in db.scalars(stmt).all()]}


@router.post("/owners/{owner_id}/review")
def review_owner(owner_id: int, body: ReviewBody, admin: User = Depends(current_admin),
                 db: Session = Depends(db_session)) -> dict:
    owner = db.get(BusOwner, owner_id)
    if owner is None:
        raise AppError(404, "Operator not found.")
    if owner.user.status != "active" and body.decision == "approve":
        raise AppError(409, "The operator has not verified their mobile number yet.")
    transitions = {
        "approve": ({"pending", "rejected"}, "approved"),
        "reject": ({"pending"}, "rejected"),
        "suspend": ({"approved"}, "suspended"),
        "reinstate": ({"suspended"}, "approved"),
    }
    allowed, target = transitions[body.decision]
    if owner.status not in allowed:
        raise AppError(409, f"Cannot {body.decision} an operator that is {owner.status}.")
    if body.decision in {"reject", "suspend"} and not (body.note or "").strip():
        raise AppError(422, "Give a reason so the operator knows what to fix.")
    before = owner.status
    owner.status = target
    owner.review_note = (body.note or "").strip() or None
    if target == "approved":
        owner.approved_by = admin.id
        owner.approved_at = datetime.now(timezone.utc)
    if body.decision == "suspend":
        for bus in owner.buses:
            if bus.status == "active":
                bus.status = "suspended"
                bus.review_note = "Operator suspended"
    audit.record(db, admin, f"operator.{body.decision}", "bus_owner", owner.id, category="user-management",
                 details=f"{owner.business_name}: {before} -> {target}. {owner.review_note or ''}".strip(),
                 before={"status": before}, after={"status": target})
    db.commit()
    return _owner_payload(db, owner)


def _bus_admin_payload(b: Bus) -> dict:
    return {
        "id": b.id,
        "plate_number": b.plate_number,
        "chassis_number": b.chassis_number,
        "seat_capacity": b.seat_capacity,
        "status": b.status,
        "review_note": b.review_note,
        "owner": {"id": b.owner.id, "business_name": b.owner.business_name, "status": b.owner.status},
        "route": {"id": b.route.id, "route_code": b.route.route_code, "name": b.route.name} if b.route else None,
        "created_at": b.created_at.isoformat(),
    }


@router.get("/buses")
def list_buses(status: str | None = None, admin: User = Depends(current_admin),
               db: Session = Depends(db_session)) -> dict:
    stmt = select(Bus).order_by(Bus.created_at.desc())
    if status:
        stmt = stmt.where(Bus.status == status)
    return {"items": [_bus_admin_payload(b) for b in db.scalars(stmt).all()]}


@router.post("/buses/{bus_id}/review")
def review_bus(bus_id: int, body: ReviewBody, admin: User = Depends(current_admin),
               db: Session = Depends(db_session)) -> dict:
    bus = db.get(Bus, bus_id)
    if bus is None:
        raise AppError(404, "Bus not found.")
    transitions = {
        "approve": ({"pending", "rejected"}, "active"),
        "reject": ({"pending"}, "rejected"),
        "suspend": ({"active", "inactive"}, "suspended"),
        "reinstate": ({"suspended"}, "active"),
    }
    allowed, target = transitions[body.decision]
    if bus.status not in allowed:
        raise AppError(409, f"Cannot {body.decision} a bus that is {bus.status}.")
    if target == "active" and bus.owner.status != "approved":
        raise AppError(409, "Approve the operator before approving their buses.")
    if body.decision in {"reject", "suspend"} and not (body.note or "").strip():
        raise AppError(422, "Give a reason for the decision.")
    before = bus.status
    bus.status = target
    bus.review_note = (body.note or "").strip() or None
    audit.record(db, admin, f"bus.{body.decision}", "bus", bus.id, category="fleet",
                 details=f"{bus.plate_number}: {before} -> {target}. {bus.review_note or ''}".strip(),
                 before={"status": before}, after={"status": target})
    db.commit()
    return _bus_admin_payload(bus)


# ------------------------------------------------------------------ routes & stages (FR-27)


class RouteBody(BaseModel):
    route_code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=2, max_length=120)
    origin: str | None = Field(default=None, max_length=80)
    destination: str | None = Field(default=None, max_length=80)
    distance_km: float | None = Field(default=None, gt=0, le=2000)


class RouteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    origin: str | None = Field(default=None, max_length=80)
    destination: str | None = Field(default=None, max_length=80)
    distance_km: float | None = Field(default=None, gt=0, le=2000)
    status: str | None = Field(default=None, pattern="^(active|inactive)$")
    max_fare_override: int | None = Field(default=None, ge=0, le=100000,
                                          description="0 clears the override")


@router.get("/routes")
def list_routes(admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    rows = db.scalars(select(Route).order_by(Route.route_code)).all()
    return {"items": [fares.route_payload(db, r) for r in rows]}


@router.get("/routes/{route_id}")
def get_route(route_id: int, admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    return fares.route_payload(db, fares.get_route(db, route_id), include_fares=True)


@router.post("/routes", status_code=201)
def create_route(body: RouteBody, admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    code = body.route_code.strip().upper()
    if db.scalar(select(Route.id).where(Route.route_code == code)):
        raise AppError(409, "A route with this code already exists.")
    route = Route(route_code=code, name=body.name.strip(), origin=(body.origin or "").strip() or None,
                  destination=(body.destination or "").strip() or None, distance_km=body.distance_km,
                  created_by=admin.id, status="active")
    db.add(route)
    db.flush()
    audit.record(db, admin, "route.created", "route", route.id, category="route",
                 details=f"Route {code} {route.name} created")
    db.commit()
    return fares.route_payload(db, route, include_fares=True)


@router.patch("/routes/{route_id}")
def update_route(route_id: int, body: RouteUpdate, admin: User = Depends(current_admin),
                 db: Session = Depends(db_session)) -> dict:
    route = fares.get_route(db, route_id)
    before = {"name": route.name, "status": route.status, "max_fare_override": route.max_fare_override}
    data = body.model_dump(exclude_unset=True)
    if data.get("status") == "inactive" and route.status == "active":
        open_count = db.scalar(select(func.count(Journey.id)).where(
            Journey.route_id == route.id, Journey.status.in_(journey_svc.OPEN_STATES))) or 0
        if open_count:
            raise AppError(409, f"{open_count} journeys are still open on this route.")
    for key in ("name", "origin", "destination", "distance_km", "status"):
        if key in data and data[key] is not None:
            setattr(route, key, data[key].strip() if isinstance(data[key], str) else data[key])
    if "max_fare_override" in data:
        value = data["max_fare_override"]
        route.max_fare_override = wallet_svc.money(value) if value else None
    audit.record(db, admin, "route.updated", "route", route.id, category="route",
                 details=f"Route {route.route_code} updated", before=before,
                 after={"name": route.name, "status": route.status, "max_fare_override": route.max_fare_override})
    db.commit()
    return fares.route_payload(db, route, include_fares=True)


class StageBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    distance_from_origin_km: float | None = Field(default=None, ge=0, le=2000)
    position: int | None = Field(default=None, ge=1, description="1-based; default appends")


@router.post("/routes/{route_id}/stages", status_code=201)
def add_stage(route_id: int, body: StageBody, admin: User = Depends(current_admin),
              db: Session = Depends(db_session)) -> dict:
    route = fares.get_route(db, route_id)
    stages = sorted(route.stages, key=lambda s: s.stage_order)
    position = min(body.position or len(stages) + 1, len(stages) + 1)
    name = body.name.strip()
    if any(s.name.lower() == name.lower() for s in stages):
        raise AppError(409, "This route already has a stage with that name.")
    for s in stages:
        if s.stage_order >= position:
            s.stage_order += 1
    stage = RouteStage(route_id=route.id, name=name, stage_order=position,
                       distance_from_origin_km=body.distance_from_origin_km)
    db.add(stage)
    db.flush()
    audit.record(db, admin, "route.stage_added", "route_stage", stage.id, category="route",
                 details=f"{route.route_code}: stage '{name}' added at position {position}")
    db.commit()
    db.refresh(route)
    return fares.route_payload(db, route, include_fares=True)


class StageUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    distance_from_origin_km: float | None = Field(default=None, ge=0, le=2000)
    is_active: bool | None = None


@router.patch("/routes/{route_id}/stages/{stage_id}")
def update_stage(route_id: int, stage_id: int, body: StageUpdate, admin: User = Depends(current_admin),
                 db: Session = Depends(db_session)) -> dict:
    route = fares.get_route(db, route_id)
    stage = fares.stage_on_route(db, route.id, stage_id, active_only=False)
    before = {"name": stage.name, "is_active": stage.is_active}
    if body.name is not None:
        stage.name = body.name.strip()
    if body.distance_from_origin_km is not None:
        stage.distance_from_origin_km = body.distance_from_origin_km
    if body.is_active is not None:
        stage.is_active = body.is_active
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "This route already has a stage with that name.") from exc
    audit.record(db, admin, "route.stage_updated", "route_stage", stage.id, category="route",
                 details=f"{route.route_code}: stage '{stage.name}' updated", before=before,
                 after={"name": stage.name, "is_active": stage.is_active})
    db.commit()
    db.refresh(route)
    return fares.route_payload(db, route, include_fares=True)


@router.delete("/routes/{route_id}/stages/{stage_id}")
def delete_stage(route_id: int, stage_id: int, admin: User = Depends(current_admin),
                 db: Session = Depends(db_session)) -> dict:
    """Remove a stage that has never been used; otherwise deactivate it instead."""
    route = fares.get_route(db, route_id)
    stage = fares.stage_on_route(db, route.id, stage_id, active_only=False)
    used = db.scalar(select(func.count(Journey.id)).where(
        or_(Journey.entry_stage_id == stage.id, Journey.exit_stage_id == stage.id))) or 0
    fare_rows = db.scalar(select(func.count(StageFare.id)).where(
        or_(StageFare.entry_stage_id == stage.id, StageFare.exit_stage_id == stage.id))) or 0
    cash_rows = db.scalar(select(func.count(CashTicket.id)).where(
        or_(CashTicket.from_stage_id == stage.id, CashTicket.to_stage_id == stage.id))) or 0
    if used or fare_rows or cash_rows:
        raise AppError(409, "This stage has fare or travel history. Deactivate it instead of deleting.")
    removed_order = stage.stage_order
    db.delete(stage)
    db.flush()
    for s in route.stages:
        if s.id != stage_id and s.stage_order > removed_order:
            s.stage_order -= 1
    audit.record(db, admin, "route.stage_deleted", "route_stage", stage_id, category="route",
                 details=f"{route.route_code}: stage '{stage.name}' deleted")
    db.commit()
    db.refresh(route)
    return fares.route_payload(db, route, include_fares=True)


# ------------------------------------------------------------------ fares (FR-28, UC-08)


class FareBody(BaseModel):
    entry_stage_id: int
    exit_stage_id: int
    fare: int = Field(gt=0, le=100000)
    both_directions: bool = True


@router.put("/routes/{route_id}/fares")
def set_fare(route_id: int, body: FareBody, admin: User = Depends(current_admin),
             db: Session = Depends(db_session)) -> dict:
    route = fares.get_route(db, route_id)
    fares.set_fare(db, admin, route, body.entry_stage_id, body.exit_stage_id, body.fare)
    if body.both_directions:
        fares.set_fare(db, admin, route, body.exit_stage_id, body.entry_stage_id, body.fare)
    db.commit()
    return fares.route_payload(db, route, include_fares=True)


class FareDelete(BaseModel):
    entry_stage_id: int
    exit_stage_id: int
    both_directions: bool = True


@router.post("/routes/{route_id}/fares/remove")
def remove_fare(route_id: int, body: FareDelete, admin: User = Depends(current_admin),
                db: Session = Depends(db_session)) -> dict:
    route = fares.get_route(db, route_id)
    fares.remove_fare(db, admin, route, body.entry_stage_id, body.exit_stage_id)
    if body.both_directions:
        try:
            fares.remove_fare(db, admin, route, body.exit_stage_id, body.entry_stage_id)
        except AppError:
            pass
    db.commit()
    return fares.route_payload(db, route, include_fares=True)


@router.get("/routes/{route_id}/fare-history")
def fare_history(route_id: int, admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    route = fares.get_route(db, route_id)
    rows = db.scalars(select(StageFare).where(StageFare.route_id == route.id)
                      .order_by(StageFare.effective_from.desc()).limit(500)).all()
    return {"items": [{
        "id": r.id, "entry_stage_id": r.entry_stage_id, "exit_stage_id": r.exit_stage_id,
        "fare": int(r.fare_amount), "effective_from": r.effective_from.isoformat(),
        "effective_to": r.effective_to.isoformat() if r.effective_to else None,
    } for r in rows]}


# ------------------------------------------------------------------ users (FR-29)


def _user_payload(db: Session, u: User) -> dict:
    data = {
        "id": u.id,
        "role": u.role,
        "full_name": u.full_name,
        "email": u.email,
        "mobile": mask_mobile(decrypt_pii(u.mobile_enc)),
        "nic": mask_nic(decrypt_pii(u.nic_enc)),
        "status": u.status,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "created_at": u.created_at.isoformat(),
    }
    if u.role == "passenger" and u.passenger is not None and u.passenger.wallet is not None:
        data["wallet"] = wallet_svc.snapshot(u.passenger.wallet)
    if u.role == "owner" and u.owner is not None:
        data["business_name"] = u.owner.business_name
    return data


@router.get("/users")
def list_users(role: str | None = Query(None, pattern="^(passenger|conductor|driver|owner|admin)$"),
               status: str | None = Query(None, pattern="^(pending_verification|active|suspended)$"),
               q: str | None = Query(None, max_length=80),
               page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
               admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == role)
    if status:
        stmt = stmt.where(User.status == status)
    if q:
        term = q.strip()
        conditions = [User.full_name.ilike(f"%{term}%"), User.email.ilike(f"%{term}%")]
        for normaliser, purpose, column in ((normalise_mobile, "mobile", User.mobile_hash),
                                            (normalise_nic, "nic", User.nic_hash)):
            try:
                conditions.append(column == blind_index(normaliser(term), purpose))
            except ValueError:
                pass
        stmt = stmt.where(or_(*conditions))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_user_payload(db, u) for u in rows], "total": total, "page": page, "page_size": page_size}


class UserStatusBody(BaseModel):
    status: str = Field(pattern="^(active|suspended)$")
    reason: str = Field(min_length=3, max_length=300)


@router.post("/users/{user_id}/status")
def set_user_status(user_id: int, body: UserStatusBody, admin: User = Depends(current_admin),
                    db: Session = Depends(db_session)) -> dict:
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, "User not found.")
    if user.id == admin.id:
        raise AppError(409, "You cannot change your own account status.")
    if user.status == "pending_verification":
        raise AppError(409, "This account has not completed mobile verification.")
    before = user.status
    user.status = body.status
    if body.status == "suspended":
        user.token_version += 1  # revoke active sessions
    if user.role == "passenger" and user.passenger and user.passenger.wallet:
        user.passenger.wallet.status = "suspended" if body.status == "suspended" else "active"
    audit.record(db, admin, "user.suspended" if body.status == "suspended" else "user.reactivated",
                 "user", user.id, category="user-management",
                 details=f"{user.full_name} ({user.role}): {before} -> {body.status}. {body.reason}",
                 before={"status": before}, after={"status": body.status})
    db.commit()
    return _user_payload(db, user)


@router.post("/users/{user_id}/reset-password")
def reset_user_password(user_id: int, background: BackgroundTasks, admin: User = Depends(current_admin),
                        db: Session = Depends(db_session)) -> dict:
    """FR-29: issue a one-time temporary password (shown once to the administrator)."""
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, "User not found.")
    mark = email_watermark(db)
    temp = generate_temporary_password()
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    user.token_version += 1
    audit.record(db, admin, "user.password_reset", "user", user.id, category="security",
                 details=f"Temporary password issued to {user.full_name} ({user.role})")
    notifications.queue_email(
        db, user, "password_changed", "Your TapRide password was reset",
        f"<p>Hi {notifications.esc(user.full_name)},</p><p>An administrator reset your password. "
        "Use the temporary password provided to you and choose a new one when you sign in.</p>",
    )
    db.commit()
    dispatch_queued_emails(db, background, mark)
    return {"temporary_password": temp}


# ------------------------------------------------------------------ exceptions (FR-33)


def _case_payload(db: Session, c: ExceptionCase) -> dict:
    j = c.journey
    pax_user = j.passenger.user
    return {
        "id": c.id,
        "case_type": c.case_type,
        "status": c.status,
        "description": c.description,
        "resolution": c.resolution,
        "resolution_note": c.resolution_note,
        "refund_amount": float(c.refund_amount) if c.refund_amount is not None else None,
        "created_at": c.created_at.isoformat(),
        "resolved_at": c.resolved_at.isoformat() if c.resolved_at else None,
        "passenger": {"name": pax_user.full_name, "mobile": mask_mobile(decrypt_pii(pax_user.mobile_enc))},
        "journey": journey_svc.journey_payload(db, j),
        "route_stages": [{"id": s.id, "name": s.name} for s in j.route.stages],
    }


@router.get("/exceptions")
def list_exceptions(status: str = Query("open", pattern="^(open|resolved|rejected|all)$"),
                    admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    journey_svc.flag_stale_journeys(db)
    db.commit()
    stmt = select(ExceptionCase).order_by(ExceptionCase.created_at.desc()).limit(200)
    if status != "all":
        stmt = stmt.where(ExceptionCase.status == status)
    return {"items": [_case_payload(db, c) for c in db.scalars(stmt).all()]}


class ResolveBody(BaseModel):
    action: str = Field(pattern="^(charge|release|refund|reject)$")
    exit_stage_id: int | None = None
    fare_amount: int | None = Field(default=None, gt=0, le=100000)
    refund_amount: int | None = Field(default=None, gt=0, le=100000)
    note: str = Field(max_length=500)


@router.post("/exceptions/{case_id}/resolve")
def resolve_exception(case_id: int, body: ResolveBody, background: BackgroundTasks,
                      admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    mark = email_watermark(db)
    case = journey_svc.resolve_exception(
        db, admin, case_id, body.action, exit_stage_id=body.exit_stage_id,
        fare_amount=body.fare_amount, refund_amount=body.refund_amount, note=body.note)
    db.commit()
    dispatch_queued_emails(db, background, mark)
    return _case_payload(db, case)


# ------------------------------------------------------------------ audit & settings (TAP-92)


@router.get("/audit-logs")
def audit_logs(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
               category: str | None = Query(None, max_length=40),
               admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    stmt = select(AuditLog)
    if category:
        stmt = stmt.where(AuditLog.category == category)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    entries = []
    for r in rows:
        changes = []
        if r.action == "settings.updated" and r.after_data and isinstance(r.after_data.get("changes"), dict):
            changes = list(r.after_data["changes"].values())
        elif r.before_data or r.after_data:
            keys = sorted(set((r.before_data or {}).keys()) | set((r.after_data or {}).keys()))
            changes = [{"field": k, "from": str((r.before_data or {}).get(k, "")),
                        "to": str((r.after_data or {}).get(k, ""))} for k in keys
                       if (r.before_data or {}).get(k) != (r.after_data or {}).get(k)]
        entries.append({
            "id": f"audit-{r.id:04d}",
            "timestamp": reports.iso(r.created_at),
            "user": r.actor_name or "System",
            "action": r.action,
            "category": r.category or "general",
            "details": r.details or "",
            "changes": changes,
            "entity": f"{r.entity_type}:{r.entity_id}",
        })
    return {"entries": entries, "total": total, "page": page, "page_size": page_size}


@router.get("/settings")
def get_settings(admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    data = settings_store.as_payload(db)
    db.commit()
    return data


@router.put("/settings")
def put_settings(body: dict, admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    return settings_store.update(db, admin, body)


# ------------------------------------------------------------------ notifications


@router.get("/notifications")
def list_notifications(status: str | None = Query(None, pattern="^(queued|sent|failed|not_configured|no_recipient)$"),
                       admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    stmt = select(EmailNotification).order_by(EmailNotification.created_at.desc()).limit(200)
    if status:
        stmt = stmt.where(EmailNotification.status == status)
    return {"items": [{
        "id": n.id, "kind": n.kind, "recipient": n.recipient, "subject": n.subject, "status": n.status,
        "attempts": n.attempts, "last_error": n.last_error, "created_at": n.created_at.isoformat(),
        "sent_at": n.sent_at.isoformat() if n.sent_at else None,
    } for n in db.scalars(stmt).all()]}


@router.post("/notifications/{notification_id}/retry")
def retry_notification(notification_id: int, admin: User = Depends(current_admin),
                       db: Session = Depends(db_session)) -> dict:
    note = notifications.retry(db, notification_id)
    return {"id": note.id, "status": note.status, "last_error": note.last_error}


# ------------------------------------------------------------------ payouts (TAP-98)


class DisburseBody(BaseModel):
    owner_id: int
    gross_amount: float = Field(gt=0)
    bank_account: str = Field(min_length=4, max_length=40)
    period_month: str = Field(pattern=r"^\d{4}-\d{2}$")


@router.post("/settlements/disburse", status_code=201)
def disburse(body: DisburseBody, admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    return settlements.disburse_settlement(db, admin, body.owner_id, body.gross_amount,
                                           body.bank_account, body.period_month)


@router.get("/settlements/tax-report")
def tax_report(period_month: str, admin: User = Depends(current_admin), db: Session = Depends(db_session)) -> dict:
    return settlements.generate_tax_report(db, period_month)


@router.get("/owners/{owner_id}/settlement")
def owner_settlement(owner_id: int, period: str = Query("monthly", pattern="^(weekly|monthly)$"),
                     anchor: date | None = None, admin: User = Depends(current_admin),
                     db: Session = Depends(db_session)) -> dict:
    owner = db.get(BusOwner, owner_id)
    if owner is None:
        raise AppError(404, "Operator not found.")
    return reports.owner_settlement_summary(db, owner, period, anchor)

