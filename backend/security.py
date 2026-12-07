"""Security primitives: passwords, JWT, PII encryption and signed QR tokens.

* Passwords and pass keys: bcrypt (SRS 4.1.4).
* Sessions: HS256 JWT with role-based expiry (FR-2) and a ``ver`` claim that is
  compared with ``users.token_version`` so password resets and suspensions
  revoke existing tokens.
* NIC / mobile: AES-256-GCM envelope at rest plus an HMAC-SHA256 blind index
  for equality lookups (SRS 4.1.4).
* QR codes: compact HMAC-SHA256 signed tokens (TAP-97 design, extended to bus
  Entry/Exit codes).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from config import get_settings

# ---------------------------------------------------------------- passwords


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


# A fixed dummy hash so a login for an unknown account costs the same as a
# real check (prevents user enumeration through response timing).
_DUMMY_HASH = bcrypt.hashpw(b"timing-equaliser", bcrypt.gensalt(rounds=12)).decode("ascii")


def burn_password_check(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


PASSWORD_RULE = "Password must be at least 8 characters and include a letter and a number."


def password_is_strong(password: str) -> bool:
    return (
        len(password) >= 8
        and len(password) <= 128
        and re.search(r"[A-Za-z]", password) is not None
        and re.search(r"\d", password) is not None
    )


def generate_temporary_password() -> str:
    # Readable, satisfies the password rule; shown once to the creator.
    return f"Tr{secrets.randbelow(10)}-{secrets.token_urlsafe(8)}"


# ---------------------------------------------------------------- JWT

STAFF_ROLES = {"conductor", "driver", "owner", "admin"}


def create_access_token(user_id: int, role: str, token_version: int) -> tuple[str, datetime]:
    settings = get_settings()
    hours = settings.jwt_passenger_hours if role == "passenger" else settings.jwt_staff_hours
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=hours)
    payload = {
        "sub": str(user_id),
        "role": role,
        "ver": token_version,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": secrets.token_hex(8),
    }
    token = jwt.encode(payload, settings.jwt_key(), algorithm=settings.jwt_algorithm)
    return token, expires


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_key(),
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "exp", "iat", "role", "ver"]},
    )


# ---------------------------------------------------------------- PII


def normalise_mobile(raw: str) -> str:
    """Normalise Sri Lankan mobile numbers to E.164 (+947XXXXXXXX)."""
    digits = re.sub(r"[\s\-()]", "", raw or "")
    if digits.startswith("+94"):
        digits = digits[3:]
    elif digits.startswith("0094"):
        digits = digits[4:]
    elif digits.startswith("94") and len(digits) == 11:
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = digits[1:]
    if not re.fullmatch(r"7\d{8}", digits):
        raise ValueError("Enter a valid Sri Lankan mobile number, e.g. 0771234567.")
    return f"+94{digits}"


def normalise_nic(raw: str) -> str:
    """Accept old (9 digits + V/X) and new (12 digits) Sri Lankan NIC formats."""
    value = re.sub(r"\s", "", raw or "").upper()
    if not re.fullmatch(r"\d{9}[VX]|\d{12}", value):
        raise ValueError("Enter a valid NIC number (e.g. 912345678V or 199123456789).")
    return value


def blind_index(value: str, purpose: str) -> str:
    key = hashlib.sha256(get_settings().pii_key() + b"|blind-index").digest()
    return hmac.new(key, f"{purpose}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def encrypt_pii(value: str) -> str:
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(get_settings().pii_key()).encrypt(nonce, value.encode("utf-8"), None)
    return "v1:" + base64.b64encode(nonce + ciphertext).decode("ascii")


def decrypt_pii(envelope: str | None) -> str | None:
    if not envelope:
        return None
    if not envelope.startswith("v1:"):
        raise ValueError("Unknown PII envelope version")
    raw = base64.b64decode(envelope[3:])
    return AESGCM(get_settings().pii_key()).decrypt(raw[:12], raw[12:], None).decode("utf-8")


def mask_mobile(mobile: str | None) -> str | None:
    if not mobile:
        return None
    return mobile[:5] + "****" + mobile[-3:]


def mask_nic(nic: str | None) -> str | None:
    if not nic:
        return None
    return nic[:2] + "*" * (len(nic) - 5) + nic[-3:]


# ---------------------------------------------------------------- OTP


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(code: str, user_id: int, purpose: str) -> str:
    key = hashlib.sha256(get_settings().jwt_key().encode("utf-8") + b"|otp").digest()
    return hmac.new(key, f"{user_id}:{purpose}:{code}".encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- QR tokens


class QrTokenError(ValueError):
    """Raised for invalid, tampered or expired QR tokens."""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def sign_qr(payload: dict[str, Any]) -> str:
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = hmac.new(get_settings().qr_key(), body.encode("ascii"), hashlib.sha256).digest()
    return f"TR1.{body}.{_b64(sig[:20])}"


def verify_qr(token: str, now: int | None = None) -> dict[str, Any]:
    token = (token or "").strip()
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "TR1" or not parts[1] or not parts[2]:
        raise QrTokenError("This is not a TapRide QR code.")
    expected = hmac.new(get_settings().qr_key(), parts[1].encode("ascii"), hashlib.sha256).digest()
    try:
        provided = _unb64(parts[2])
    except ValueError as exc:
        raise QrTokenError("This QR code is invalid.") from exc
    if not hmac.compare_digest(provided, expected[:20]):
        raise QrTokenError("This QR code could not be verified.")
    try:
        payload = json.loads(_unb64(parts[1]).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise QrTokenError("This QR code is malformed.") from exc
    exp = payload.get("exp")
    current = int(time.time()) if now is None else int(now)
    if exp is not None and int(exp) < current:
        raise QrTokenError("This QR code has expired. Scan the latest code.")
    return payload
