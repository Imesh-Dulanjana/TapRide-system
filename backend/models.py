"""SQLAlchemy ORM models for TapRide (PostgreSQL 15+).

Derived from the approved schema design (docs/database/schema.md, Issue #19)
and the SRS functional requirements. Offline-synchronisation structures from
the original design (``journey_events`` and the ``pending_sync`` journey state)
were removed by the updated, online-only specification.

Conventions
  * Money is ``NUMERIC(12,2)`` in LKR, never float. Fares and top-ups are
    validated as whole rupees by the services.
  * Timestamps are ``TIMESTAMPTZ`` in UTC.
  * Enumerations are TEXT + CHECK constraints.
  * NIC and mobile numbers are stored as an AES-256-GCM envelope plus a keyed
    HMAC "blind index" used for unique lookups (SRS 4.1.4).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Money = Numeric(12, 2)


class Base(DeclarativeBase):
    pass


def _ts(nullable: bool = False, default_now: bool = True) -> Mapped[Any]:
    if default_now:
        return mapped_column(DateTime(timezone=True), nullable=nullable, server_default=func.now())
    return mapped_column(DateTime(timezone=True), nullable=nullable)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


# ---------------------------------------------------------------------------
# 1. Identity
# ---------------------------------------------------------------------------

USER_ROLES = ("passenger", "conductor", "driver", "owner", "admin")
USER_STATUSES = ("pending_verification", "active", "suspended")


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"role IN {USER_ROLES}", name="ck_users_role"),
        CheckConstraint(f"status IN {USER_STATUSES}", name="ck_users_status"),
        Index("idx_users_role_status", "role", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    mobile_enc: Mapped[str] = mapped_column(Text, nullable=False)
    mobile_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    email: Mapped[str | None] = mapped_column(Text, unique=True)
    nic_enc: Mapped[str | None] = mapped_column(Text)
    nic_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending_verification")
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Incremented on password change/reset and suspension to revoke old JWTs.
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    passenger: Mapped[Passenger | None] = relationship(back_populates="user", uselist=False)
    owner: Mapped[BusOwner | None] = relationship(
        back_populates="user", uselist=False, foreign_keys="BusOwner.user_id"
    )
    crew: Mapped[CrewMember | None] = relationship(back_populates="user", uselist=False)


class OtpCode(Base):
    __tablename__ = "otp_codes"
    __table_args__ = (
        CheckConstraint("purpose IN ('register', 'password_reset')", name="ck_otp_purpose"),
        Index("idx_otp_user_purpose", "user_id", "purpose"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Passenger(Base):
    __tablename__ = "passengers"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    # Fallback 4 (NIC / pass key): hashed personal PIN set by the passenger.
    pass_key_hash: Mapped[str | None] = mapped_column(Text)
    pass_key_failures: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    pass_key_locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    low_balance_alerted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="passenger")
    wallet: Mapped[Wallet] = relationship(back_populates="passenger", uselist=False)


# ---------------------------------------------------------------------------
# 2. Wallet
# ---------------------------------------------------------------------------


class Wallet(TimestampMixin, Base):
    """balance = funds owned; held_balance = active maximum-fare holds (FR-10)."""

    __tablename__ = "wallets"
    __table_args__ = (
        CheckConstraint("balance >= 0", name="ck_wallets_balance"),
        CheckConstraint("held_balance >= 0", name="ck_wallets_held"),
        CheckConstraint("held_balance <= balance", name="wallets_hold_within_balance"),
        CheckConstraint("status IN ('active', 'suspended', 'closed')", name="ck_wallets_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    passenger_id: Mapped[int] = mapped_column(
        ForeignKey("passengers.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    balance: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    held_balance: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    available_balance: Mapped[Decimal] = mapped_column(
        Money, Computed("balance - held_balance", persisted=True)
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="LKR")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")

    passenger: Mapped[Passenger] = relationship(back_populates="wallet")


TX_TYPES = ("topup", "fare", "hold", "hold_release", "refund", "adjustment")


class WalletTransaction(Base):
    """Append-only wallet ledger."""

    __tablename__ = "wallet_transactions"
    __table_args__ = (
        CheckConstraint(f"type IN {TX_TYPES}", name="ck_wallet_tx_type"),
        CheckConstraint("amount > 0", name="ck_wallet_tx_amount"),
        CheckConstraint("balance_after >= 0", name="ck_wallet_tx_balance_after"),
        CheckConstraint("held_after >= 0", name="ck_wallet_tx_held_after"),
        CheckConstraint("status IN ('completed', 'failed')", name="ck_wallet_tx_status"),
        Index("idx_wallet_tx_wallet_time", "wallet_id", text("created_at DESC")),
        Index("idx_wallet_tx_journey", "journey_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(
        ForeignKey("wallets.id", ondelete="CASCADE"), nullable=False
    )
    journey_id: Mapped[int | None] = mapped_column(ForeignKey("journeys.id", ondelete="SET NULL"))
    topup_id: Mapped[int | None] = mapped_column(ForeignKey("topups.id", ondelete="SET NULL"))
    type: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Money, nullable=False)
    held_after: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="completed")
    reference: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, unique=True, server_default=func.gen_random_uuid()
    )
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


TOPUP_STATUSES = ("pending", "completed", "failed", "cancelled", "expired")


class Topup(TimestampMixin, Base):
    """A Stripe Checkout top-up attempt. The wallet is credited only after
    Stripe confirms payment (webhook or verified session lookup)."""

    __tablename__ = "topups"
    __table_args__ = (
        CheckConstraint(f"status IN {TOPUP_STATUSES}", name="ck_topups_status"),
        CheckConstraint("amount > 0", name="ck_topups_amount"),
        Index("idx_topups_wallet", "wallet_id", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    reference: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, unique=True, server_default=func.gen_random_uuid()
    )
    wallet_id: Mapped[int] = mapped_column(
        ForeignKey("wallets.id", ondelete="CASCADE"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="LKR")
    provider: Mapped[str] = mapped_column(Text, nullable=False, server_default="stripe")
    provider_session_id: Mapped[str | None] = mapped_column(Text, unique=True)
    provider_payment_intent: Mapped[str | None] = mapped_column(Text)
    checkout_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    failure_reason: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------------------
# 3. Fleet, crew and routes
# ---------------------------------------------------------------------------


class BusOwner(TimestampMixin, Base):
    __tablename__ = "bus_owners"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'suspended')", name="ck_owner_status"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    business_name: Mapped[str] = mapped_column(Text, nullable=False)
    brn: Mapped[str | None] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    review_note: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="owner", foreign_keys=[user_id])
    buses: Mapped[list[Bus]] = relationship(back_populates="owner")


class Route(TimestampMixin, Base):
    __tablename__ = "routes"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive')", name="ck_routes_status"),
        CheckConstraint("distance_km IS NULL OR distance_km > 0", name="ck_routes_distance"),
        CheckConstraint(
            "max_fare_override IS NULL OR max_fare_override > 0", name="ck_routes_max_fare"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    route_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str | None] = mapped_column(Text)
    destination: Mapped[str | None] = mapped_column(Text)
    distance_km: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    # Maximum-fare hold (FR-10): defaults to the highest active stage fare on
    # the route; an administrator may set an explicit override.
    max_fare_override: Mapped[Decimal | None] = mapped_column(Money)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    stages: Mapped[list[RouteStage]] = relationship(
        back_populates="route", order_by="RouteStage.stage_order"
    )


class RouteStage(Base):
    __tablename__ = "route_stages"
    __table_args__ = (
        CheckConstraint("stage_order > 0", name="ck_stage_order"),
        CheckConstraint(
            "distance_from_origin_km IS NULL OR distance_from_origin_km >= 0",
            name="ck_stage_distance",
        ),
        UniqueConstraint("route_id", "stage_order", name="uq_route_stage_order",
                         deferrable=True, initially="DEFERRED"),
        UniqueConstraint("route_id", "name", name="uq_route_stage_name"),
        UniqueConstraint("route_id", "id", name="uq_route_stage_identity"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    route_id: Mapped[int] = mapped_column(
        ForeignKey("routes.id", ondelete="CASCADE"), nullable=False
    )
    stage_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    distance_from_origin_km: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    route: Mapped[Route] = relationship(back_populates="stages")


class StageFare(Base):
    """Versioned stage-to-stage fare table (FR-11, FR-28).

    Updating a fare closes the current row (``effective_to``) and inserts a new
    one, so journeys are always priced with the fare in force at boarding time.
    """

    __tablename__ = "stage_fares"
    __table_args__ = (
        ForeignKeyConstraint(
            ["route_id", "entry_stage_id"],
            ["route_stages.route_id", "route_stages.id"],
            name="fk_stage_fares_entry",
        ),
        ForeignKeyConstraint(
            ["route_id", "exit_stage_id"],
            ["route_stages.route_id", "route_stages.id"],
            name="fk_stage_fares_exit",
        ),
        CheckConstraint("entry_stage_id <> exit_stage_id", name="chk_stage_fares_distinct"),
        CheckConstraint("fare_amount > 0", name="ck_stage_fares_amount"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="chk_stage_fares_window"
        ),
        Index("idx_stage_fares_lookup", "route_id", "entry_stage_id", "exit_stage_id"),
        Index(
            "uq_stage_fare_current",
            "route_id",
            "entry_stage_id",
            "exit_stage_id",
            unique=True,
            postgresql_where=text("effective_to IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    route_id: Mapped[int] = mapped_column(ForeignKey("routes.id"), nullable=False)
    entry_stage_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    exit_stage_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fare_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


BUS_STATUSES = ("pending", "active", "inactive", "suspended", "rejected")


class Bus(TimestampMixin, Base):
    __tablename__ = "buses"
    __table_args__ = (
        CheckConstraint(f"status IN {BUS_STATUSES}", name="ck_buses_status"),
        CheckConstraint("seat_capacity > 0", name="ck_buses_capacity"),
        Index("idx_buses_owner", "owner_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("bus_owners.id", ondelete="CASCADE"), nullable=False
    )
    plate_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    chassis_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    route_id: Mapped[int | None] = mapped_column(ForeignKey("routes.id", ondelete="SET NULL"))
    seat_capacity: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    review_note: Mapped[str | None] = mapped_column(Text)
    # Stage the conductor has marked as the bus's current position. Encoded in
    # the dynamic Entry/Exit QR codes.
    current_stage_id: Mapped[int | None] = mapped_column(
        ForeignKey("route_stages.id", ondelete="SET NULL")
    )
    current_stage_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Incremented to invalidate previously printed static QR codes (FR-32).
    static_qr_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    owner: Mapped[BusOwner] = relationship(back_populates="buses")
    route: Mapped[Route | None] = relationship()
    current_stage: Mapped[RouteStage | None] = relationship()


class CrewMember(Base):
    __tablename__ = "crew_members"
    __table_args__ = (
        CheckConstraint("crew_role IN ('conductor', 'driver')", name="ck_crew_role"),
        CheckConstraint(
            "crew_role <> 'driver' OR license_number IS NOT NULL", name="chk_driver_license"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("bus_owners.id", ondelete="CASCADE"), nullable=False
    )
    crew_role: Mapped[str] = mapped_column(Text, nullable=False)
    license_number: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="crew")


class CrewAssignment(Base):
    """Crew to bus assignment for a date range, optionally a named trip/shift (FR-23)."""

    __tablename__ = "crew_assignments"
    __table_args__ = (
        CheckConstraint(
            "assigned_to IS NULL OR assigned_to >= assigned_from", name="chk_assignment_window"
        ),
        Index("idx_crew_assignments_bus", "bus_id", "assigned_to"),
        Index("idx_crew_assignments_crew", "crew_id", "assigned_to"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    crew_id: Mapped[int] = mapped_column(
        ForeignKey("crew_members.id", ondelete="CASCADE"), nullable=False
    )
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.id", ondelete="CASCADE"), nullable=False)
    assigned_from: Mapped[date] = mapped_column(Date, nullable=False)
    assigned_to: Mapped[date | None] = mapped_column(Date)
    shift_label: Mapped[str | None] = mapped_column(Text)
    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    crew: Mapped[CrewMember] = relationship()
    bus: Mapped[Bus] = relationship()


# ---------------------------------------------------------------------------
# 4. Journeys, holds, receipts, cash tickets
# ---------------------------------------------------------------------------

JOURNEY_STATUSES = ("initiated", "in_progress", "completed", "exception")
SCAN_METHODS = ("dynamic_qr", "static_qr", "conductor_qr", "nic_passkey")


class Journey(TimestampMixin, Base):
    __tablename__ = "journeys"
    __table_args__ = (
        CheckConstraint(f"status IN {JOURNEY_STATUSES}", name="ck_journeys_status"),
        CheckConstraint(f"entry_method IN {SCAN_METHODS}", name="ck_journeys_entry_method"),
        CheckConstraint(
            f"exit_method IS NULL OR exit_method IN {SCAN_METHODS}", name="ck_journeys_exit_method"
        ),
        CheckConstraint("hold_amount >= 0", name="ck_journeys_hold"),
        CheckConstraint("fare_amount IS NULL OR fare_amount >= 0", name="ck_journeys_fare"),
        CheckConstraint("exit_time IS NULL OR exit_time >= entry_time", name="chk_journey_times"),
        # A passenger may only have one open journey at a time (FR-9/FR-14).
        Index(
            "uq_journey_open_per_passenger",
            "passenger_id",
            unique=True,
            postgresql_where=text("status IN ('initiated', 'in_progress')"),
        ),
        Index("idx_journeys_passenger_time", "passenger_id", text("entry_time DESC")),
        Index("idx_journeys_bus_time", "bus_id", text("entry_time DESC")),
        Index("idx_journeys_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    reference: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, unique=True, server_default=func.gen_random_uuid()
    )
    passenger_id: Mapped[int] = mapped_column(
        ForeignKey("passengers.id", ondelete="RESTRICT"), nullable=False
    )
    wallet_id: Mapped[int] = mapped_column(
        ForeignKey("wallets.id", ondelete="RESTRICT"), nullable=False
    )
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.id", ondelete="RESTRICT"), nullable=False)
    route_id: Mapped[int] = mapped_column(
        ForeignKey("routes.id", ondelete="RESTRICT"), nullable=False
    )
    entry_stage_id: Mapped[int] = mapped_column(
        ForeignKey("route_stages.id", ondelete="RESTRICT"), nullable=False
    )
    exit_stage_id: Mapped[int | None] = mapped_column(
        ForeignKey("route_stages.id", ondelete="RESTRICT")
    )
    entry_method: Mapped[str] = mapped_column(Text, nullable=False)
    exit_method: Mapped[str | None] = mapped_column(Text)
    entry_conductor_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL")
    )
    exit_conductor_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL")
    )
    entry_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    exit_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hold_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    fare_amount: Mapped[Decimal | None] = mapped_column(Money)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="initiated")
    exception_reason: Mapped[str | None] = mapped_column(Text)
    # Set by the retention job after 90 days; archived journeys are read-only.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    passenger: Mapped[Passenger] = relationship()
    bus: Mapped[Bus] = relationship()
    route: Mapped[Route] = relationship()
    entry_stage: Mapped[RouteStage] = relationship(foreign_keys=[entry_stage_id])
    exit_stage: Mapped[RouteStage | None] = relationship(foreign_keys=[exit_stage_id])
    receipt: Mapped[Receipt | None] = relationship(back_populates="journey", uselist=False)


class WalletHold(Base):
    __tablename__ = "wallet_holds"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_wallet_holds_amount"),
        CheckConstraint("status IN ('active', 'released', 'captured')", name="ck_wallet_holds_status"),
        Index("idx_wallet_holds_wallet", "wallet_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(
        ForeignKey("wallets.id", ondelete="CASCADE"), nullable=False
    )
    journey_id: Mapped[int] = mapped_column(
        ForeignKey("journeys.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Receipt(Base):
    """Digital receipt for a completed journey (FR-7)."""

    __tablename__ = "receipts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    receipt_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    journey_id: Mapped[int] = mapped_column(
        ForeignKey("journeys.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    fare_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    hold_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    released_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Money, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    journey: Mapped[Journey] = relationship(back_populates="receipt")


class CashTicket(Base):
    """Manual cash ticket recorded by a conductor (FR-31, fallback 5)."""

    __tablename__ = "cash_tickets"
    __table_args__ = (
        CheckConstraint("fare_amount > 0", name="ck_cash_fare"),
        CheckConstraint("passenger_count > 0", name="ck_cash_passengers"),
        Index("idx_cash_tickets_bus_time", "bus_id", text("issued_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # Client-generated id that makes a double-tapped "Record" button harmless.
    client_reference: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, unique=True)
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.id", ondelete="RESTRICT"), nullable=False)
    route_id: Mapped[int] = mapped_column(
        ForeignKey("routes.id", ondelete="RESTRICT"), nullable=False
    )
    conductor_id: Mapped[int] = mapped_column(
        ForeignKey("crew_members.id", ondelete="RESTRICT"), nullable=False
    )
    from_stage_id: Mapped[int] = mapped_column(
        ForeignKey("route_stages.id", ondelete="RESTRICT"), nullable=False
    )
    to_stage_id: Mapped[int] = mapped_column(
        ForeignKey("route_stages.id", ondelete="RESTRICT"), nullable=False
    )
    fare_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    passenger_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    # Fare from the fare table at the time of recording, for audit comparison.
    table_fare_amount: Mapped[Decimal | None] = mapped_column(Money)
    note: Mapped[str | None] = mapped_column(Text)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    bus: Mapped[Bus] = relationship()
    route: Mapped[Route] = relationship()
    from_stage: Mapped[RouteStage] = relationship(foreign_keys=[from_stage_id])
    to_stage: Mapped[RouteStage] = relationship(foreign_keys=[to_stage_id])


class QrNonce(Base):
    """One-time nonces of passenger wallet QR codes (replay protection, TAP-97)."""

    __tablename__ = "qr_nonces"

    nonce: Mapped[str] = mapped_column(Text, primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


EXCEPTION_TYPES = ("missed_exit", "fare_dispute", "fare_unavailable", "same_stage_exit")


class ExceptionCase(TimestampMixin, Base):
    """Exception workflow with administrator review (FR-33)."""

    __tablename__ = "exception_cases"
    __table_args__ = (
        CheckConstraint(f"case_type IN {EXCEPTION_TYPES}", name="ck_exception_type"),
        CheckConstraint("status IN ('open', 'resolved', 'rejected')", name="ck_exception_status"),
        Index("idx_exception_status", "status", text("created_at DESC")),
        Index(
            "uq_exception_open_per_journey",
            "journey_id",
            "case_type",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    case_type: Mapped[str] = mapped_column(Text, nullable=False)
    journey_id: Mapped[int] = mapped_column(
        ForeignKey("journeys.id", ondelete="RESTRICT"), nullable=False
    )
    raised_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    resolution: Mapped[str | None] = mapped_column(Text)
    resolution_note: Mapped[str | None] = mapped_column(Text)
    refund_amount: Mapped[Decimal | None] = mapped_column(Money)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    journey: Mapped[Journey] = relationship()


# ---------------------------------------------------------------------------
# 5. Notifications, audit, settings, settlements
# ---------------------------------------------------------------------------

EMAIL_STATUSES = ("queued", "sent", "failed", "not_configured", "no_recipient")


class EmailNotification(Base):
    """Outgoing transactional email via Brevo (FR-34, FR-35).

    ``sent`` is recorded only when Brevo accepts the message (HTTP 2xx).
    """

    __tablename__ = "email_notifications"
    __table_args__ = (
        CheckConstraint(f"status IN {EMAIL_STATUSES}", name="ck_email_status"),
        Index("idx_email_status", "status", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    recipient: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    html_body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    provider_message_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    """Append-only audit trail; retained indefinitely (SRS 3.1.8)."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("idx_audit_entity", "entity_type", "entity_id"),
        Index("idx_audit_created", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_name: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(Text)
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    before_data: Mapped[dict | None] = mapped_column(JSONB)
    after_data: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SystemSettings(Base):
    """Single-row system configuration (TAP-92)."""

    __tablename__ = "system_settings"
    __table_args__ = (CheckConstraint("id = 1", name="ck_settings_singleton"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Settlement(TimestampMixin, Base):
    """Owner settlement payout batch (TAP-98)."""

    __tablename__ = "settlements"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PROCESSING', 'COMPLETED', 'FAILED')", name="ck_settlements_status"
        ),
        Index("idx_settlements_period", "period_month"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    batch_ref: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("bus_owners.id"), nullable=False)
    period_month: Mapped[str] = mapped_column(String(7), nullable=False)
    gross_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    commission_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    net_payout: Mapped[Decimal] = mapped_column(Money, nullable=False)
    bank_account: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    gateway_reference: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
