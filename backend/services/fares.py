"""Route, stage and fare table logic (FR-11, FR-27, FR-28)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from deps import AppError
from models import Route, RouteStage, StageFare, User
from services import audit
from services.wallet import money


def fare_at(
    db: Session, route_id: int, entry_stage_id: int, exit_stage_id: int, at: datetime
) -> Decimal | None:
    """Fare in force at ``at`` for the exact entry -> exit stage pair."""
    row = db.scalar(
        select(StageFare.fare_amount).where(
            StageFare.route_id == route_id,
            StageFare.entry_stage_id == entry_stage_id,
            StageFare.exit_stage_id == exit_stage_id,
            StageFare.effective_from <= at,
            or_(StageFare.effective_to.is_(None), StageFare.effective_to > at),
        )
    )
    return money(row) if row is not None else None


def current_fare(db: Session, route_id: int, entry_stage_id: int, exit_stage_id: int) -> Decimal | None:
    return fare_at(db, route_id, entry_stage_id, exit_stage_id, datetime.now(timezone.utc))


def max_fare(db: Session, route: Route) -> Decimal | None:
    """Maximum-fare hold for a route (FR-10).

    Administrator override if set, otherwise the highest fare currently in the
    route's fare table. ``None`` means no fares are configured.
    """
    if route.max_fare_override is not None:
        return money(route.max_fare_override)
    highest = db.scalar(
        select(func.max(StageFare.fare_amount)).where(
            StageFare.route_id == route.id, StageFare.effective_to.is_(None)
        )
    )
    return money(highest) if highest is not None else None


def get_route(db: Session, route_id: int, *, active_only: bool = False) -> Route:
    route = db.get(Route, route_id)
    if route is None:
        raise AppError(404, "Route not found.")
    if active_only and route.status != "active":
        raise AppError(409, "This route is not active.")
    return route


def stage_on_route(db: Session, route_id: int, stage_id: int, *, active_only: bool = True) -> RouteStage:
    stage = db.get(RouteStage, stage_id)
    if stage is None or stage.route_id != route_id:
        raise AppError(400, "That stage is not on this bus's route.")
    if active_only and not stage.is_active:
        raise AppError(400, "That stage is no longer in use.")
    return stage


def set_fare(
    db: Session,
    actor: User,
    route: Route,
    entry_stage_id: int,
    exit_stage_id: int,
    amount: int,
) -> StageFare:
    """UC-08: create/update a fare, closing the previous version, with audit."""
    if amount <= 0 or amount > 100000:
        raise AppError(422, "Fare must be a whole number of rupees between 1 and 100,000.")
    if entry_stage_id == exit_stage_id:
        raise AppError(422, "Entry and exit stage must be different.")
    entry = stage_on_route(db, route.id, entry_stage_id, active_only=False)
    exit_ = stage_on_route(db, route.id, exit_stage_id, active_only=False)

    now = datetime.now(timezone.utc)
    existing = db.scalar(
        select(StageFare)
        .where(
            StageFare.route_id == route.id,
            StageFare.entry_stage_id == entry_stage_id,
            StageFare.exit_stage_id == exit_stage_id,
            StageFare.effective_to.is_(None),
        )
        .with_for_update()
    )
    old_amount = money(existing.fare_amount) if existing else None
    if existing is not None:
        if old_amount == money(amount):
            return existing
        existing.effective_to = now
        db.flush()
    fare = StageFare(
        route_id=route.id,
        entry_stage_id=entry_stage_id,
        exit_stage_id=exit_stage_id,
        fare_amount=money(amount),
        effective_from=now,
        created_by=actor.id,
    )
    db.add(fare)
    db.flush()
    audit.record(
        db, actor, "fare.updated" if existing else "fare.created", "stage_fare", fare.id,
        category="route",
        details=(
            f"{route.route_code}: {entry.name} -> {exit_.name} "
            f"{'Rs. ' + format(old_amount, ',.0f') if old_amount is not None else 'new'} -> Rs. {amount:,}"
        ),
        before={"fare": old_amount} if old_amount is not None else None,
        after={"fare": amount, "route": route.route_code, "entry": entry.name, "exit": exit_.name},
    )
    return fare


def remove_fare(db: Session, actor: User, route: Route, entry_stage_id: int, exit_stage_id: int) -> None:
    existing = db.scalar(
        select(StageFare).where(
            StageFare.route_id == route.id,
            StageFare.entry_stage_id == entry_stage_id,
            StageFare.exit_stage_id == exit_stage_id,
            StageFare.effective_to.is_(None),
        ).with_for_update()
    )
    if existing is None:
        raise AppError(404, "No current fare for that stage pair.")
    existing.effective_to = datetime.now(timezone.utc)
    audit.record(
        db, actor, "fare.removed", "stage_fare", existing.id, category="route",
        details=f"{route.route_code}: fare for stage pair {entry_stage_id}->{exit_stage_id} withdrawn",
        before={"fare": existing.fare_amount},
    )


def fare_table(db: Session, route: Route) -> list[dict]:
    rows = db.scalars(
        select(StageFare).where(StageFare.route_id == route.id, StageFare.effective_to.is_(None))
    ).all()
    return [
        {
            "id": r.id,
            "entry_stage_id": r.entry_stage_id,
            "exit_stage_id": r.exit_stage_id,
            "fare": int(r.fare_amount),
            "effective_from": r.effective_from.isoformat(),
        }
        for r in rows
    ]


def route_payload(db: Session, route: Route, *, include_fares: bool = False) -> dict:
    data = {
        "id": route.id,
        "route_code": route.route_code,
        "name": route.name,
        "origin": route.origin,
        "destination": route.destination,
        "distance_km": float(route.distance_km) if route.distance_km is not None else None,
        "status": route.status,
        "max_fare_override": int(route.max_fare_override) if route.max_fare_override is not None else None,
        "max_fare": (lambda m: int(m) if m is not None else None)(max_fare(db, route)),
        "stages": [
            {
                "id": s.id,
                "stage_order": s.stage_order,
                "name": s.name,
                "distance_from_origin_km": (
                    float(s.distance_from_origin_km) if s.distance_from_origin_km is not None else None
                ),
                "is_active": s.is_active,
            }
            for s in sorted(route.stages, key=lambda s: s.stage_order)
        ],
    }
    if include_fares:
        data["fares"] = fare_table(db, route)
    return data
