"""Passenger endpoints: wallet, top-ups, journeys, receipts, disputes."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from deps import AppError, PassengerCtx, current_passenger, db_session
from models import Journey, Topup, WalletHold
from routers.common import dispatch_queued_emails, email_watermark
from security import hash_password
from services import journeys as journey_svc
from services import payments, qr, reports, wallet as wallet_svc

router = APIRouter(prefix="/api/v1/passenger", tags=["passenger"])


# ------------------------------------------------------------------ wallet


@router.get("/wallet")
def wallet(ctx: PassengerCtx = Depends(current_passenger), db: Session = Depends(db_session)) -> dict:
    """FR-5: balance, held balance and available balance."""
    return wallet_svc.snapshot(wallet_svc.wallet_for_passenger(db, ctx.passenger.id))


@router.get("/wallet/summary")
def wallet_summary(ctx: PassengerCtx = Depends(current_passenger), db: Session = Depends(db_session)) -> dict:
    """TAP-96 wallet summary."""
    return reports.passenger_wallet_summary(db, wallet_svc.wallet_for_passenger(db, ctx.passenger.id))


@router.get("/transactions")
def transactions(
    page: int = Query(1, ge=1),
    page_size: int = Query(5, ge=1, le=100),
    date_from: date | None = None,
    date_to: date | None = None,
    ctx: PassengerCtx = Depends(current_passenger),
    db: Session = Depends(db_session),
) -> dict:
    """FR-6 / TAP-96: wallet transaction history with optional date filter."""
    w = wallet_svc.wallet_for_passenger(db, ctx.passenger.id)
    return reports.passenger_transactions(db, w, page, page_size, date_from, date_to)


@router.get("/journeys")
def journeys(
    page: int = Query(1, ge=1),
    page_size: int = Query(5, ge=1, le=100),
    ctx: PassengerCtx = Depends(current_passenger),
    db: Session = Depends(db_session),
) -> dict:
    return reports.passenger_journeys(db, ctx.passenger.id, page, page_size)


# ------------------------------------------------------------------ top-up


class TopupBody(BaseModel):
    amount: int = Field(description="Whole rupees (LKR)")


@router.post("/topups", status_code=201)
def create_topup(body: TopupBody, ctx: PassengerCtx = Depends(current_passenger),
                 db: Session = Depends(db_session)) -> dict:
    """FR-4: start a Stripe Checkout (test mode) top-up. Balance changes only after payment is confirmed."""
    topup = payments.create_topup(db, ctx.user, ctx.passenger, body.amount)
    return payments.topup_payload(topup)


@router.get("/topups")
def list_topups(ctx: PassengerCtx = Depends(current_passenger), db: Session = Depends(db_session)) -> dict:
    w = wallet_svc.wallet_for_passenger(db, ctx.passenger.id)
    rows = db.scalars(select(Topup).where(Topup.wallet_id == w.id).order_by(Topup.created_at.desc()).limit(20)).all()
    return {"items": [payments.topup_payload(t) for t in rows]}


@router.post("/topups/{reference}/confirm")
def confirm_topup(reference: str, background: BackgroundTasks, cancelled: bool = False,
                  ctx: PassengerCtx = Depends(current_passenger), db: Session = Depends(db_session)) -> dict:
    """Check the payment status with Stripe after returning from Checkout."""
    mark = email_watermark(db)
    topup = payments.confirm_topup(db, ctx.passenger, reference, cancelled=cancelled)
    dispatch_queued_emails(db, background, mark)
    data = payments.topup_payload(topup)
    data["wallet"] = wallet_svc.snapshot(wallet_svc.wallet_for_passenger(db, ctx.passenger.id))
    return data


# ------------------------------------------------------------------ journeys


class ScanBody(BaseModel):
    qr_token: str = Field(max_length=2000)
    stage_id: int | None = Field(default=None, description="Required for printed/static QR codes")


@router.get("/journeys/active")
def active_journey(ctx: PassengerCtx = Depends(current_passenger), db: Session = Depends(db_session)) -> dict:
    journey_svc.flag_stale_journeys(db, passenger_id=ctx.passenger.id)
    db.commit()
    j = db.scalar(select(Journey).where(Journey.passenger_id == ctx.passenger.id,
                                        Journey.status.in_(journey_svc.OPEN_STATES)))
    # Journeys flagged as exceptions keep their hold until an administrator resolves them.
    review = db.scalars(select(Journey).join(WalletHold, WalletHold.journey_id == Journey.id)
                        .where(Journey.passenger_id == ctx.passenger.id, Journey.status == "exception",
                               WalletHold.status == "active")
                        .order_by(Journey.entry_time.desc())).all()
    return {"journey": journey_svc.journey_payload(db, j) if j else None,
            "under_review": [journey_svc.journey_payload(db, r) for r in review]}


@router.post("/scan/preview")
def scan_preview(body: ScanBody, ctx: PassengerCtx = Depends(current_passenger),
                 db: Session = Depends(db_session)) -> dict:
    """Decode a bus QR so the app can show the bus/route and ask for a stage when needed."""
    code, bus = qr.parse_bus_code(db, body.qr_token)
    route = bus.route
    current = bus.current_stage_id
    return {
        "kind": code.kind,
        "static": code.static,
        "stage_id": code.stage_id,
        "suggested_stage_id": code.stage_id or current,
        "bus": {"id": bus.id, "plate_number": bus.plate_number},
        "route": {"id": route.id, "route_code": route.route_code, "name": route.name,
                  "stages": [{"id": s.id, "name": s.name, "stage_order": s.stage_order}
                             for s in route.stages if s.is_active]} if route else None,
    }


@router.post("/journeys/entry", status_code=201)
def scan_entry(body: ScanBody, ctx: PassengerCtx = Depends(current_passenger),
               db: Session = Depends(db_session)) -> dict:
    """FR-9/FR-10 (UC-02): scan the bus Entry QR, open the journey and hold the maximum fare."""
    code, bus = qr.parse_bus_code(db, body.qr_token)
    if code.kind != "entry":
        raise AppError(400, "This is the Exit QR. Scan the Entry QR when you board.")
    stage_id = code.stage_id if not code.static else body.stage_id
    journey = journey_svc.start_journey(
        db, ctx.passenger, bus, stage_id, "static_qr" if code.static else "dynamic_qr")
    db.commit()
    return {"journey": journey_svc.journey_payload(db, journey),
            "wallet": wallet_svc.snapshot(wallet_svc.wallet_for_passenger(db, ctx.passenger.id))}


@router.post("/journeys/exit")
def scan_exit(body: ScanBody, background: BackgroundTasks,
              ctx: PassengerCtx = Depends(current_passenger), db: Session = Depends(db_session)) -> dict:
    """FR-11/FR-12 (UC-03): scan the Exit QR, settle the actual fare and release the remainder."""
    mark = email_watermark(db)
    code, bus = qr.parse_bus_code(db, body.qr_token)
    if code.kind != "exit":
        raise AppError(400, "This is the Entry QR. Scan the Exit QR when you get off.")
    journey = journey_svc.open_journey_for_bus(db, ctx.passenger.id, bus)
    stage_id = code.stage_id if not code.static else body.stage_id
    outcome = journey_svc.end_journey(db, journey, stage_id, "static_qr" if code.static else "dynamic_qr")
    db.commit()
    dispatch_queued_emails(db, background, mark)
    return _exit_response(db, ctx, outcome)


def _exit_response(db: Session, ctx: PassengerCtx, outcome: journey_svc.ExitOutcome) -> dict:
    j = outcome.journey
    data = {
        "journey": journey_svc.journey_payload(db, j),
        "wallet": wallet_svc.snapshot(wallet_svc.wallet_for_passenger(db, ctx.passenger.id)),
        "exception": None,
        "receipt": None,
    }
    if outcome.exception is not None:
        data["exception"] = {"id": outcome.exception.id, "type": outcome.exception.case_type,
                             "message": outcome.exception.description}
    elif j.receipt is not None:
        data["receipt"] = journey_svc.receipt_payload(db, j)["receipt"]
    return data


@router.get("/journeys/{journey_id}")
def journey_detail(journey_id: int, ctx: PassengerCtx = Depends(current_passenger),
                   db: Session = Depends(db_session)) -> dict:
    j = db.get(Journey, journey_id)
    if j is None or j.passenger_id != ctx.passenger.id:
        raise AppError(404, "Journey not found.")
    return journey_svc.journey_payload(db, j)


@router.get("/journeys/{journey_id}/receipt")
def receipt(journey_id: int, ctx: PassengerCtx = Depends(current_passenger),
            db: Session = Depends(db_session)) -> dict:
    """FR-7: digital receipt for a completed journey."""
    j = db.get(Journey, journey_id)
    if j is None or j.passenger_id != ctx.passenger.id:
        raise AppError(404, "Journey not found.")
    return journey_svc.receipt_payload(db, j)


class DisputeBody(BaseModel):
    description: str = Field(max_length=1000)


@router.post("/journeys/{journey_id}/dispute", status_code=201)
def dispute(journey_id: int, body: DisputeBody, ctx: PassengerCtx = Depends(current_passenger),
            db: Session = Depends(db_session)) -> dict:
    """FR-33: raise a fare dispute for administrator review."""
    case = journey_svc.raise_dispute(db, ctx.user, ctx.passenger, journey_id, body.description)
    db.commit()
    return {"id": case.id, "status": case.status, "message": "Your dispute was submitted for review."}


# ------------------------------------------------------------------ QR / pass key


@router.post("/wallet-qr")
def wallet_qr(ctx: PassengerCtx = Depends(current_passenger)) -> dict:
    """Rolling 30-second wallet QR for conductor-assisted scanning (FR-13)."""
    return qr.passenger_token(ctx.passenger.id)


class PassKeyBody(BaseModel):
    pass_key: str = Field(min_length=4, max_length=6, pattern=r"^\d{4,6}$")


@router.put("/pass-key")
def set_pass_key(body: PassKeyBody, ctx: PassengerCtx = Depends(current_passenger),
                 db: Session = Depends(db_session)) -> dict:
    """Set the 4-6 digit pass key used with the NIC fallback (fallback 4)."""
    ctx.passenger.pass_key_hash = hash_password(body.pass_key)
    ctx.passenger.pass_key_failures = 0
    ctx.passenger.pass_key_locked_until = None
    db.commit()
    return {"has_pass_key": True}
