"""QR code tokens and rendering (FR-8, FR-13, FR-32).

Token kinds (all HMAC-signed, see ``security.sign_qr``):

* ``bus`` - dynamic Entry/Exit code shown on the conductor's device. Encodes
  the bus, entry/exit direction and the stage the conductor has selected.
  Valid for ``BUS_QR_TTL`` seconds and refreshed automatically.
* ``bus-static`` - printed code fixed inside the bus (fallback 2). Has no
  stage and no expiry; the passenger confirms the stage in the app. Owners
  can revoke printed codes by regenerating them (version bump).
* ``pax`` - passenger wallet code scanned by a conductor (fallback 3,
  FR-13). Rolling 30-second token with a one-time nonce (TAP-97 design).
"""

from __future__ import annotations

import io
import secrets
import time
from datetime import datetime, timezone

import qrcode
import qrcode.image.svg
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from deps import AppError
from models import Bus, QrNonce
from security import QrTokenError, sign_qr, verify_qr

BUS_QR_TTL = 60
PASSENGER_QR_TTL = 30


def render_svg(data: str) -> str:
    img = qrcode.make(
        data,
        image_factory=qrcode.image.svg.SvgPathImage,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")


def bus_dynamic_token(bus: Bus, kind: str, stage_id: int) -> dict:
    if kind not in {"entry", "exit"}:
        raise AppError(422, "kind must be entry or exit.")
    now = int(time.time())
    token = sign_qr({"t": "bus", "b": bus.id, "k": kind, "s": stage_id, "iat": now,
                     "exp": now + BUS_QR_TTL})
    return {"token": token, "kind": kind, "stage_id": stage_id, "expires_at": now + BUS_QR_TTL,
            "expires_in": BUS_QR_TTL, "svg": render_svg(token)}


def bus_static_token(bus: Bus, kind: str) -> str:
    if kind not in {"entry", "exit"}:
        raise AppError(422, "kind must be entry or exit.")
    return sign_qr({"t": "bus-static", "b": bus.id, "k": kind, "v": bus.static_qr_version})


def passenger_token(passenger_id: int) -> dict:
    now = int(time.time())
    nonce = secrets.token_urlsafe(12)
    token = sign_qr({"t": "pax", "p": passenger_id, "n": nonce, "iat": now,
                     "exp": now + PASSENGER_QR_TTL})
    return {"token": token, "expires_at": now + PASSENGER_QR_TTL,
            "expires_in": PASSENGER_QR_TTL, "svg": render_svg(token)}


class ScannedBusCode:
    def __init__(self, bus_id: int, kind: str, stage_id: int | None, static: bool) -> None:
        self.bus_id = bus_id
        self.kind = kind
        self.stage_id = stage_id
        self.static = static


def parse_bus_code(db: Session, token: str) -> tuple[ScannedBusCode, Bus]:
    try:
        payload = verify_qr(token)
    except QrTokenError as exc:
        raise AppError(400, str(exc)) from exc
    kind = payload.get("t")
    if kind not in {"bus", "bus-static"}:
        raise AppError(400, "This is not a bus Entry/Exit QR code.")
    bus = db.get(Bus, int(payload["b"]))
    if bus is None:
        raise AppError(400, "This bus is not registered with TapRide.")
    if bus.status != "active":
        raise AppError(409, "This bus is not approved for TapRide payments. Pay the conductor in cash.")
    if kind == "bus-static" and int(payload.get("v", 0)) != bus.static_qr_version:
        raise AppError(400, "This printed QR code has been replaced. Ask the conductor for help.")
    return (
        ScannedBusCode(bus.id, payload["k"], payload.get("s"), static=(kind == "bus-static")),
        bus,
    )


def consume_passenger_token(db: Session, token: str) -> int:
    """Verify a passenger wallet QR and burn its nonce (replay-proof)."""
    try:
        payload = verify_qr(token)
    except QrTokenError as exc:
        raise AppError(400, str(exc)) from exc
    if payload.get("t") != "pax" or not payload.get("n"):
        raise AppError(400, "This is not a passenger wallet QR code.")
    nonce = QrNonce(
        nonce=str(payload["n"]),
        expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc),
    )
    try:
        with db.begin_nested():
            db.add(nonce)
            db.flush()
    except IntegrityError as exc:
        raise AppError(409, "This passenger QR code was already used. Ask the passenger to refresh it.") from exc
    return int(payload["p"])
