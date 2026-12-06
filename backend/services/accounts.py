"""Registration, OTP verification, login and password management (FR-1, FR-2, FR-29)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from config import get_settings
from deps import AppError
from models import BusOwner, CrewMember, OtpCode, Passenger, User
from security import (
    PASSWORD_RULE,
    blind_index,
    burn_password_check,
    create_access_token,
    decrypt_pii,
    encrypt_pii,
    generate_otp,
    hash_otp,
    hash_password,
    mask_mobile,
    mask_nic,
    normalise_mobile,
    normalise_nic,
    password_is_strong,
    verify_password,
)
from services import audit, notifications, settings_store, wallet as wallet_svc

logger = logging.getLogger("tapride.accounts")


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not (2 <= len(name) <= 120):
        raise AppError(422, "Enter your full name (2 to 120 characters).")
    return name


def _clean_email(email: str | None) -> str | None:
    if email is None or not email.strip():
        return None
    from email_validator import EmailNotValidError, validate_email

    try:
        return validate_email(email.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise AppError(422, "Enter a valid email address.") from exc


def _check_password(password: str) -> None:
    if not password_is_strong(password):
        raise AppError(422, PASSWORD_RULE)


def _assert_unique(db: Session, mobile_hash: str, nic_hash: str | None, email: str | None) -> None:
    if db.scalar(select(User.id).where(User.mobile_hash == mobile_hash)):
        raise AppError(409, "An account with this mobile number already exists.")
    if nic_hash and db.scalar(select(User.id).where(User.nic_hash == nic_hash)):
        raise AppError(409, "An account with this NIC number already exists.")
    if email and db.scalar(select(User.id).where(User.email == email)):
        raise AppError(409, "An account with this email address already exists.")


def build_user(
    db: Session,
    *,
    role: str,
    full_name: str,
    mobile: str,
    nic: str | None,
    email: str | None,
    password: str,
    status: str,
    must_change_password: bool = False,
) -> User:
    try:
        mobile_n = normalise_mobile(mobile)
        nic_n = normalise_nic(nic) if nic else None
    except ValueError as exc:
        raise AppError(422, str(exc)) from exc
    email_n = _clean_email(email)
    mobile_hash = blind_index(mobile_n, "mobile")
    nic_hash = blind_index(nic_n, "nic") if nic_n else None
    _assert_unique(db, mobile_hash, nic_hash, email_n)
    user = User(
        role=role,
        full_name=_clean_name(full_name),
        mobile_enc=encrypt_pii(mobile_n),
        mobile_hash=mobile_hash,
        nic_enc=encrypt_pii(nic_n) if nic_n else None,
        nic_hash=nic_hash,
        email=email_n,
        password_hash=hash_password(password),
        status=status,
        must_change_password=must_change_password,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "An account with these details already exists.") from exc
    return user


# ------------------------------------------------------------------- OTP


def issue_otp(db: Session, user: User, purpose: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    recent = db.scalar(
        select(OtpCode)
        .where(OtpCode.user_id == user.id, OtpCode.purpose == purpose)
        .order_by(OtpCode.created_at.desc())
    )
    if recent is not None and recent.created_at > now - timedelta(seconds=30):
        raise AppError(429, "Please wait 30 seconds before requesting another code.")
    for old in db.scalars(
        select(OtpCode).where(
            OtpCode.user_id == user.id, OtpCode.purpose == purpose, OtpCode.consumed_at.is_(None)
        )
    ):
        old.consumed_at = now
    code = generate_otp()
    db.add(
        OtpCode(
            user_id=user.id,
            purpose=purpose,
            code_hash=hash_otp(code, user.id, purpose),
            expires_at=now + timedelta(seconds=settings.otp_ttl_seconds),
        )
    )
    db.flush()
    # No SMS gateway is specified in the SRS; see README "OTP delivery".
    if not settings.is_production:
        logger.info("OTP for %s (%s): %s", mask_mobile(decrypt_pii(user.mobile_enc)), purpose, code)
    return code


def verify_otp(db: Session, user: User, purpose: str, code: str) -> None:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    otp = db.scalar(
        select(OtpCode)
        .where(OtpCode.user_id == user.id, OtpCode.purpose == purpose, OtpCode.consumed_at.is_(None))
        .order_by(OtpCode.created_at.desc())
        .with_for_update()
    )
    if otp is None or otp.expires_at < now:
        raise AppError(400, "The code has expired. Request a new one.")
    if otp.attempts >= settings.otp_max_attempts:
        raise AppError(429, "Too many incorrect attempts. Request a new code.")
    if otp.code_hash != hash_otp((code or "").strip(), user.id, purpose):
        otp.attempts += 1
        db.commit()
        raise AppError(400, "Incorrect code. Check the SMS and try again.")
    otp.consumed_at = now


def otp_response(code: str) -> dict:
    data: dict = {"otp_sent": True}
    settings = get_settings()
    if settings.otp_dev_echo and not settings.is_production:
        data["dev_otp"] = code
    return data


def find_by_mobile(db: Session, mobile: str) -> User | None:
    try:
        mobile_n = normalise_mobile(mobile)
    except ValueError:
        return None
    return db.scalar(select(User).where(User.mobile_hash == blind_index(mobile_n, "mobile")))


# ------------------------------------------------------------- registration


def register_passenger(db: Session, *, full_name: str, mobile: str, nic: str, email: str | None,
                       password: str) -> tuple[User, str]:
    _check_password(password)
    if not nic:
        raise AppError(422, "NIC number is required.")
    user = build_user(db, role="passenger", full_name=full_name, mobile=mobile, nic=nic,
                      email=email, password=password, status="pending_verification")
    code = issue_otp(db, user, "register")
    db.commit()
    return user, code


def register_owner(db: Session, *, full_name: str, mobile: str, nic: str, email: str | None,
                   password: str, business_name: str, brn: str | None) -> tuple[User, str]:
    _check_password(password)
    business_name = " ".join((business_name or "").split())
    if not (2 <= len(business_name) <= 120):
        raise AppError(422, "Enter the business name.")
    brn = (brn or "").strip().upper() or None
    if brn and db.scalar(select(BusOwner.id).where(BusOwner.brn == brn)):
        raise AppError(409, "This business registration number is already registered.")
    user = build_user(db, role="owner", full_name=full_name, mobile=mobile, nic=nic,
                      email=email, password=password, status="pending_verification")
    db.add(BusOwner(user_id=user.id, business_name=business_name, brn=brn, status="pending"))
    code = issue_otp(db, user, "register")
    db.commit()
    return user, code


def resend_registration_otp(db: Session, mobile: str) -> str | None:
    user = find_by_mobile(db, mobile)
    if user is None or user.status != "pending_verification":
        return None
    code = issue_otp(db, user, "register")
    db.commit()
    return code


def complete_registration(db: Session, mobile: str, code: str) -> User:
    user = find_by_mobile(db, mobile)
    if user is None or user.status != "pending_verification":
        raise AppError(400, "No pending registration for this mobile number.")
    verify_otp(db, user, "register", code)
    user.status = "active"
    if user.role == "passenger":
        passenger = Passenger(user_id=user.id)
        db.add(passenger)
        db.flush()
        wallet_svc.create_wallet(db, passenger)  # FR-3
    elif user.role == "owner" and settings_store.get(db, "userManagement.autoApproveBusOwners"):
        owner = db.scalar(select(BusOwner).where(BusOwner.user_id == user.id))
        if owner is not None:
            owner.status = "approved"
            owner.approved_at = datetime.now(timezone.utc)
            owner.review_note = "Auto-approved by system setting"
    audit.record(db, user, "user.registered", "user", user.id, category="user-management",
                 details=f"{user.role} account verified by OTP")
    db.commit()
    return user


# ------------------------------------------------------------------ login


def login(db: Session, identifier: str, password: str) -> tuple[User, str, datetime]:
    identifier = (identifier or "").strip()
    user: User | None
    if "@" in identifier:
        user = db.scalar(select(User).where(User.email == identifier.lower()))
    else:
        user = find_by_mobile(db, identifier)
    if user is None:
        burn_password_check(password)
        raise AppError(401, "Incorrect mobile number/email or password.")
    if not verify_password(password, user.password_hash):
        raise AppError(401, "Incorrect mobile number/email or password.")
    if user.status == "pending_verification":
        raise AppError(403, "Verify your mobile number with the OTP before signing in.")
    if user.status == "suspended":
        raise AppError(403, "This account is suspended. Contact TapRide support.")
    user.last_login_at = datetime.now(timezone.utc)
    token, expires = create_access_token(user.id, user.role, user.token_version)
    db.commit()
    return user, token, expires


def refresh(user: User) -> tuple[str, datetime]:
    return create_access_token(user.id, user.role, user.token_version)


def change_password(db: Session, user: User, current: str, new: str) -> tuple[str, datetime]:
    if not verify_password(current, user.password_hash):
        raise AppError(400, "Your current password is incorrect.")
    _check_password(new)
    if verify_password(new, user.password_hash):
        raise AppError(422, "Choose a password different from the current one.")
    user.password_hash = hash_password(new)
    user.must_change_password = False
    user.token_version += 1
    audit.record(db, user, "user.password_changed", "user", user.id, category="security",
                 details="Password changed by the account holder")
    notifications.queue_email(
        db, user, "password_changed", "Your TapRide password was changed",
        f"<p>Hi {notifications.esc(user.full_name)},</p><p>Your password was changed. If this "
        "was not you, contact TapRide support immediately.</p>",
    )
    db.commit()
    return create_access_token(user.id, user.role, user.token_version)


def start_password_reset(db: Session, mobile: str) -> str | None:
    user = find_by_mobile(db, mobile)
    if user is None or user.status != "active":
        return None  # do not reveal whether an account exists
    code = issue_otp(db, user, "password_reset")
    db.commit()
    return code


def finish_password_reset(db: Session, mobile: str, code: str, new_password: str) -> None:
    user = find_by_mobile(db, mobile)
    if user is None or user.status != "active":
        raise AppError(400, "The code is invalid or has expired.")
    _check_password(new_password)
    verify_otp(db, user, "password_reset", code)
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.token_version += 1
    audit.record(db, user, "user.password_reset", "user", user.id, category="security",
                 details="Password reset with mobile OTP")
    notifications.queue_email(
        db, user, "password_changed", "Your TapRide password was reset",
        f"<p>Hi {notifications.esc(user.full_name)},</p><p>Your password was reset using a mobile "
        "OTP. If this was not you, contact TapRide support immediately.</p>",
    )
    db.commit()


# ---------------------------------------------------------------- profiles


def profile(db: Session, user: User) -> dict:
    data = {
        "id": user.id,
        "role": user.role,
        "full_name": user.full_name,
        "email": user.email,
        "mobile": mask_mobile(decrypt_pii(user.mobile_enc)),
        "nic": mask_nic(decrypt_pii(user.nic_enc)),
        "status": user.status,
        "must_change_password": user.must_change_password,
    }
    if user.role == "owner":
        owner = db.scalar(select(BusOwner).where(BusOwner.user_id == user.id))
        if owner:
            data["owner"] = {"id": owner.id, "business_name": owner.business_name,
                             "brn": owner.brn, "status": owner.status,
                             "review_note": owner.review_note}
    if user.role in {"conductor", "driver"}:
        crew = db.scalar(select(CrewMember).where(CrewMember.user_id == user.id))
        if crew:
            data["crew"] = {"id": crew.id, "crew_role": crew.crew_role,
                            "license_number": crew.license_number}
    if user.role == "passenger":
        passenger = db.scalar(select(Passenger).where(Passenger.user_id == user.id))
        if passenger:
            data["passenger"] = {"id": passenger.id, "has_pass_key": passenger.pass_key_hash is not None}
    return data
