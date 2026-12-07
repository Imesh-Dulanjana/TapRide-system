"""Authentication endpoints (FR-1, FR-2, password reset)."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from deps import current_user, db_session
from models import User
from routers.common import dispatch_queued_emails, email_watermark
from services import accounts

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class PassengerRegister(BaseModel):
    full_name: str = Field(max_length=120)
    mobile: str = Field(max_length=20)
    nic: str = Field(max_length=16)
    email: str | None = Field(default=None, max_length=254)
    password: str = Field(max_length=128)


class OwnerRegister(PassengerRegister):
    business_name: str = Field(max_length=120)
    brn: str | None = Field(default=None, max_length=40)


class VerifyOtp(BaseModel):
    mobile: str = Field(max_length=20)
    code: str = Field(min_length=6, max_length=6)


class MobileOnly(BaseModel):
    mobile: str = Field(max_length=20)


class LoginBody(BaseModel):
    identifier: str = Field(max_length=254, description="Mobile number or email")
    password: str = Field(max_length=128)


class ResetBody(BaseModel):
    mobile: str = Field(max_length=20)
    code: str = Field(min_length=6, max_length=6)
    new_password: str = Field(max_length=128)


class ChangePassword(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


def _session(db: Session, user: User, token: str, expires) -> dict:
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires.isoformat(),
        "user": accounts.profile(db, user),
    }


@router.post("/register", status_code=201)
def register_passenger(body: PassengerRegister, db: Session = Depends(db_session)) -> dict:
    """Create a passenger account and send a mobile OTP (FR-1)."""
    _, code = accounts.register_passenger(
        db, full_name=body.full_name, mobile=body.mobile, nic=body.nic, email=body.email,
        password=body.password,
    )
    return {"message": "Enter the 6-digit code sent to your mobile.", **accounts.otp_response(code)}


@router.post("/register/owner", status_code=201)
def register_owner(body: OwnerRegister, db: Session = Depends(db_session)) -> dict:
    """Create a bus owner (operator) account pending admin approval (FR-26)."""
    _, code = accounts.register_owner(
        db, full_name=body.full_name, mobile=body.mobile, nic=body.nic, email=body.email,
        password=body.password, business_name=body.business_name, brn=body.brn,
    )
    return {"message": "Enter the 6-digit code sent to your mobile.", **accounts.otp_response(code)}


@router.post("/verify-otp")
def verify_registration(body: VerifyOtp, db: Session = Depends(db_session)) -> dict:
    """Verify the mobile OTP, activate the account and create the wallet (FR-1, FR-3)."""
    user = accounts.complete_registration(db, body.mobile, body.code)
    token, expires = accounts.refresh(user)
    return _session(db, user, token, expires)


@router.post("/resend-otp")
def resend_otp(body: MobileOnly, db: Session = Depends(db_session)) -> dict:
    code = accounts.resend_registration_otp(db, body.mobile)
    data = {"message": "If a registration is pending for this number, a new code was sent."}
    if code:
        data.update(accounts.otp_response(code))
    return data


@router.post("/login")
def login(body: LoginBody, db: Session = Depends(db_session)) -> dict:
    """Sign in with mobile number (or email) and password; returns a JWT (FR-2)."""
    user, token, expires = accounts.login(db, body.identifier, body.password)
    return _session(db, user, token, expires)


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(db_session)) -> dict:
    return accounts.profile(db, user)


@router.post("/refresh")
def refresh(user: User = Depends(current_user), db: Session = Depends(db_session)) -> dict:
    """Issue a fresh token while the session is active (inactivity-based expiry)."""
    token, expires = accounts.refresh(user)
    return _session(db, user, token, expires)


@router.post("/password/forgot")
def forgot_password(body: MobileOnly, db: Session = Depends(db_session)) -> dict:
    code = accounts.start_password_reset(db, body.mobile)
    data = {"message": "If an account exists for this number, a reset code was sent by SMS."}
    if code:
        data.update(accounts.otp_response(code))
    return data


@router.post("/password/reset")
def reset_password(body: ResetBody, background: BackgroundTasks,
                   db: Session = Depends(db_session)) -> dict:
    mark = email_watermark(db)
    accounts.finish_password_reset(db, body.mobile, body.code, body.new_password)
    dispatch_queued_emails(db, background, mark)
    return {"message": "Password updated. Sign in with your new password."}


@router.post("/password/change")
def change_password(body: ChangePassword, background: BackgroundTasks,
                    user: User = Depends(current_user), db: Session = Depends(db_session)) -> dict:
    mark = email_watermark(db)
    token, expires = accounts.change_password(db, user, body.current_password, body.new_password)
    dispatch_queued_emails(db, background, mark)
    return _session(db, user, token, expires)
