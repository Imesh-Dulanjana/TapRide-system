"""Unauthenticated endpoints: fare transparency and signed webhooks."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import get_settings
from deps import AppError, db_session
from models import Route
from routers.common import dispatch_queued_emails, email_watermark
from services import fares, payments, settlements

router = APIRouter(prefix="/api/v1", tags=["public"])


@router.get("/routes")
def public_routes(db: Session = Depends(db_session)) -> dict:
    """Objective 11: route and stage-based fare transparency for passengers."""
    rows = db.scalars(select(Route).where(Route.status == "active").order_by(Route.route_code)).all()
    return {"items": [fares.route_payload(db, r) for r in rows]}


@router.get("/routes/{route_id}")
def public_route(route_id: int, db: Session = Depends(db_session)) -> dict:
    route = fares.get_route(db, route_id, active_only=True)
    data = fares.route_payload(db, route, include_fares=True)
    data["stages"] = [s for s in data["stages"] if s["is_active"]]
    return data


@router.post("/payments/stripe/webhook", include_in_schema=False)
async def stripe_webhook(request: Request, background: BackgroundTasks,
                         stripe_signature: str | None = Header(default=None),
                         db: Session = Depends(db_session)) -> dict:
    """Stripe ``checkout.session.*`` events; the signature is verified before use."""
    payload = await request.body()
    event = payments.verify_webhook(payload, stripe_signature)
    mark = email_watermark(db)
    status = payments.handle_webhook(db, event)
    dispatch_queued_emails(db, background, mark)
    return {"received": True, "status": status}


class PayoutWebhookRequest(BaseModel):
    batch_ref: str
    status: str
    gateway_reference: str | None = None


@router.post("/webhooks/payout-status", tags=["settlements"])
def payout_webhook(body: PayoutWebhookRequest,
                   x_tapride_webhook_secret: str | None = Header(default=None),
                   db: Session = Depends(db_session)) -> dict:
    """TAP-98: payout gateway status callback, authenticated with a shared secret."""
    secret = get_settings().payout_webhook_secret
    if secret is None or not secret.get_secret_value():
        raise AppError(503, "Payout webhook is not configured.")
    if not x_tapride_webhook_secret or not hmac.compare_digest(
        x_tapride_webhook_secret.encode(), secret.get_secret_value().encode()
    ):
        raise AppError(401, "Invalid webhook secret.")
    return settlements.process_payout_webhook(db, body.batch_ref, body.status, body.gateway_reference)
