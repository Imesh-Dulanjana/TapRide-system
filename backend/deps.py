"""Shared FastAPI dependencies: database session, current user and RBAC."""

from __future__ import annotations

from collections.abc import Callable, Generator
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import get_db
from models import BusOwner, CrewMember, Passenger, User
from security import decode_access_token

bearer = HTTPBearer(auto_error=False)


class AppError(Exception):
    """Domain error converted to ``{"detail": ...}`` with the given status."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def db_session() -> Generator[Session, None, None]:
    yield from get_db()


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(db_session),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Not signed in.")
    try:
        claims = decode_access_token(credentials.credentials)
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Your session has expired. Please sign in again.") from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized("Invalid session. Please sign in again.") from exc

    user = db.get(User, int(claims["sub"]))
    if user is None or user.token_version != claims["ver"] or user.role != claims["role"]:
        raise _unauthorized("Your session is no longer valid. Please sign in again.")
    if user.status == "suspended":
        raise HTTPException(status_code=403, detail="This account is suspended. Contact TapRide support.")
    if user.status != "active":
        raise HTTPException(status_code=403, detail="Verify your mobile number to continue.")
    return user


def require_roles(*roles: str) -> Callable[[User], User]:
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="You do not have permission for this action.")
        if user.must_change_password:
            raise HTTPException(
                status_code=403, detail="Change your temporary password before continuing."
            )
        return user

    return checker


@dataclass
class PassengerCtx:
    user: User
    passenger: Passenger


def current_passenger(
    user: User = Depends(require_roles("passenger")), db: Session = Depends(db_session)
) -> PassengerCtx:
    passenger = db.scalar(select(Passenger).where(Passenger.user_id == user.id))
    if passenger is None:
        raise HTTPException(status_code=403, detail="Passenger profile not found.")
    return PassengerCtx(user=user, passenger=passenger)


@dataclass
class OwnerCtx:
    user: User
    owner: BusOwner


def current_owner(
    user: User = Depends(require_roles("owner")), db: Session = Depends(db_session)
) -> OwnerCtx:
    owner = db.scalar(select(BusOwner).where(BusOwner.user_id == user.id))
    if owner is None:
        raise HTTPException(status_code=403, detail="Bus owner profile not found.")
    return OwnerCtx(user=user, owner=owner)


def approved_owner(ctx: OwnerCtx = Depends(current_owner)) -> OwnerCtx:
    if ctx.owner.status != "approved":
        raise HTTPException(
            status_code=403,
            detail="Your operator account is awaiting administrator approval.",
        )
    return ctx


@dataclass
class CrewCtx:
    user: User
    crew: CrewMember


def _crew(role: str):
    def dep(
        user: User = Depends(require_roles(role)), db: Session = Depends(db_session)
    ) -> CrewCtx:
        crew = db.scalar(select(CrewMember).where(CrewMember.user_id == user.id))
        if crew is None or crew.crew_role != role:
            raise HTTPException(status_code=403, detail="Crew profile not found.")
        return CrewCtx(user=user, crew=crew)

    return dep


current_conductor = _crew("conductor")
current_driver = _crew("driver")
current_admin = require_roles("admin")
