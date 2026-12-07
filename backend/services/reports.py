"""Read models and reports (FR-6, FR-24, FR-25, FR-30, SRS 3.1.10).

All figures are computed from database records; the business day is
Asia/Colombo. Online-only change: "pending sync" columns from the SRS report
definitions are replaced by "open journeys" (fare holds not yet settled) and
"exceptions" awaiting review.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from deps import AppError
from models import (
    Bus,
    BusOwner,
    CashTicket,
    CrewMember,
    EmailNotification,
    ExceptionCase,
    Journey,
    Receipt,
    RouteStage,
    Topup,
    User,
    Wallet,
    WalletTransaction,
)
from services.wallet import money

LOCAL_TZ = ZoneInfo("Asia/Colombo")


def local_day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=LOCAL_TZ)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


def today_local() -> date:
    return datetime.now(LOCAL_TZ).date()


def parse_range(date_from: date | None, date_to: date | None, default_days: int = 30) -> tuple[datetime, datetime, date, date]:
    end_day = date_to or today_local()
    start_day = date_from or (end_day - timedelta(days=default_days - 1))
    if start_day > end_day:
        raise AppError(422, "The start date must be on or before the end date.")
    if (end_day - start_day).days > 366:
        raise AppError(422, "Choose a date range of one year or less.")
    start, _ = local_day_bounds(start_day)
    _, end = local_day_bounds(end_day)
    return start, end, start_day, end_day


def iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if value else None


def whole(value: Decimal | float | int | None) -> int:
    return int(round(float(value or 0)))


def _stage_names(db: Session, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    return dict(db.execute(select(RouteStage.id, RouteStage.name).where(RouteStage.id.in_(ids))).all())


# ===================================================================== passenger


TX_KIND = {
    "topup": ("top-up", "Wallet Top-Up", "credit"),
    "fare": ("journey-fare", "Journey Fare", "debit"),
    "hold": ("fare-hold", "Maximum-Fare Hold", "debit"),
    "hold_release": ("hold-released", "Hold Released", "credit"),
    "refund": ("refund", "Fare Refund", "credit"),
    "adjustment": ("adjustment", "Balance Adjustment", "credit"),
}


def passenger_wallet_summary(db: Session, wallet: Wallet) -> dict:
    totals = dict(
        db.execute(
            select(WalletTransaction.type, func.coalesce(func.sum(WalletTransaction.amount), 0))
            .where(WalletTransaction.wallet_id == wallet.id, WalletTransaction.status == "completed")
            .group_by(WalletTransaction.type)
        ).all()
    )
    return {
        "current_balance": whole(wallet.balance),
        "held_balance": whole(wallet.held_balance),
        "available_balance": whole(money(wallet.balance) - money(wallet.held_balance)),
        "total_top_ups": whole(totals.get("topup")),
        "total_journey_fares": whole(totals.get("fare")),
        "updated_at": iso(wallet.updated_at),
    }


def _page(items: list, page: int, page_size: int, has_more: bool) -> dict:
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "has_more": has_more,
        "next_page": page + 1 if has_more else None,
    }


def passenger_transactions(db: Session, wallet: Wallet, page: int, page_size: int,
                           date_from: date | None = None, date_to: date | None = None) -> dict:
    stmt = select(WalletTransaction).where(WalletTransaction.wallet_id == wallet.id)
    if date_from or date_to:
        start, end, _, _ = parse_range(date_from, date_to, default_days=3650 if not date_from else 30)
        stmt = stmt.where(WalletTransaction.created_at >= start, WalletTransaction.created_at < end)
    rows = db.scalars(
        stmt.order_by(WalletTransaction.created_at.desc(), WalletTransaction.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size + 1)
    ).all()
    has_more = len(rows) > page_size
    rows = rows[:page_size]

    journey_ids = {r.journey_id for r in rows if r.journey_id}
    receipts = set(
        db.scalars(select(Receipt.journey_id).where(Receipt.journey_id.in_(journey_ids))).all()
    ) if journey_ids else set()
    active_holds = set()
    if journey_ids:
        from models import WalletHold

        active_holds = set(db.scalars(
            select(WalletHold.journey_id).where(WalletHold.journey_id.in_(journey_ids),
                                                WalletHold.status == "active")
        ).all())

    items = []
    for r in rows:
        kind, title, direction = TX_KIND[r.type]
        status = "COMPLETED"
        if r.type == "refund":
            status = "REFUNDED"
        elif r.type == "hold" and r.journey_id in active_holds:
            status = "ON HOLD"
        items.append({
            "id": f"txn_{r.id}",
            "kind": kind,
            "title": title,
            "subtitle": r.description or "",
            "occurred_at": iso(r.created_at),
            "amount": whole(r.amount),
            "direction": direction,
            "status": status,
            "has_receipt": r.type == "fare" and r.journey_id in receipts,
            "journey_id": r.journey_id,
            "balance_after": whole(r.balance_after),
        })
    return _page(items, page, page_size, has_more)


JOURNEY_STATUS_LABEL = {
    "initiated": "IN PROGRESS",
    "in_progress": "IN PROGRESS",
    "completed": "COMPLETED",
    "exception": "EXCEPTION",
}


def passenger_journeys(db: Session, passenger_id: int, page: int, page_size: int) -> dict:
    rows = db.scalars(
        select(Journey)
        .where(Journey.passenger_id == passenger_id)
        .order_by(Journey.entry_time.desc(), Journey.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size + 1)
    ).all()
    has_more = len(rows) > page_size
    rows = rows[:page_size]
    names = _stage_names(db, {r.entry_stage_id for r in rows} | {r.exit_stage_id for r in rows if r.exit_stage_id})
    items = [
        {
            "id": f"journey_{j.id}",
            "journey_id": j.id,
            "route_number": j.route.route_code,
            "from": names.get(j.entry_stage_id, ""),
            "to": names.get(j.exit_stage_id, "—") if j.exit_stage_id else "—",
            "occurred_at": iso(j.exit_time or j.entry_time),
            "fare": whole(j.fare_amount) if j.fare_amount is not None else whole(j.hold_amount),
            "status": JOURNEY_STATUS_LABEL[j.status],
            "has_receipt": j.receipt is not None,
            "bus_plate": j.bus.plate_number,
        }
        for j in rows
    ]
    return _page(items, page, page_size, has_more)


# ===================================================================== owner


def _owner_bus_ids(db: Session, owner: BusOwner, bus_id: int | None = None) -> list[int]:
    stmt = select(Bus.id).where(Bus.owner_id == owner.id)
    if bus_id is not None:
        stmt = stmt.where(Bus.id == bus_id)
    ids = list(db.scalars(stmt).all())
    if bus_id is not None and not ids:
        raise AppError(404, "Bus not found in your fleet.")
    return ids


def _digital_revenue(db: Session, bus_ids: list[int], start: datetime, end: datetime) -> Decimal:
    if not bus_ids:
        return Decimal(0)
    return money(db.scalar(
        select(func.coalesce(func.sum(Journey.fare_amount), 0)).where(
            Journey.bus_id.in_(bus_ids), Journey.status == "completed",
            Journey.exit_time >= start, Journey.exit_time < end)
    ))


def _cash_revenue(db: Session, bus_ids: list[int], start: datetime, end: datetime) -> Decimal:
    if not bus_ids:
        return Decimal(0)
    return money(db.scalar(
        select(func.coalesce(func.sum(CashTicket.fare_amount * CashTicket.passenger_count), 0)).where(
            CashTicket.bus_id.in_(bus_ids), CashTicket.issued_at >= start, CashTicket.issued_at < end)
    ))


def owner_dashboard_summary(db: Session, user: User, owner: BusOwner) -> dict:
    bus_ids = _owner_bus_ids(db, owner)
    start, end = local_day_bounds(today_local())
    initials = "".join(p[0] for p in user.full_name.split()[:2]).upper() or "?"
    total_journeys = db.scalar(
        select(func.count(Journey.id)).where(Journey.bus_id.in_(bus_ids), Journey.entry_time >= start,
                                             Journey.entry_time < end)
    ) if bus_ids else 0
    active_buses = db.scalar(select(func.count(Bus.id)).where(Bus.owner_id == owner.id,
                                                              Bus.status == "active")) or 0
    return {
        "operator": {"name": user.full_name, "initials": initials,
                     "role": f"Bus Owner · {owner.business_name}"},
        # True when the operator is approved and has at least one approved bus in service.
        "operationsOnline": owner.status == "approved" and active_buses > 0,
        "approvalStatus": owner.status,
        "stats": {
            "totalBuses": len(bus_ids),
            "activeBuses": active_buses,
            "totalJourneys": total_journeys or 0,
            "crewMembers": db.scalar(select(func.count(CrewMember.id)).where(CrewMember.owner_id == owner.id)) or 0,
        },
        "generatedAt": iso(datetime.now(timezone.utc)),
    }


def owner_dashboard_revenue(db: Session, owner: BusOwner) -> dict:
    bus_ids = _owner_bus_ids(db, owner)
    today = today_local()
    t_start, t_end = local_day_bounds(today)
    y_start, y_end = local_day_bounds(today - timedelta(days=1))
    today_total = _digital_revenue(db, bus_ids, t_start, t_end) + _cash_revenue(db, bus_ids, t_start, t_end)
    yesterday_total = _digital_revenue(db, bus_ids, y_start, y_end) + _cash_revenue(db, bus_ids, y_start, y_end)
    pct = round(float((today_total - yesterday_total) / yesterday_total * 100), 1) if yesterday_total else 0.0

    hourly: dict[int, Decimal] = {h: Decimal(0) for h in range(5, 21)}
    if bus_ids:
        for ts, amount in db.execute(
            select(Journey.exit_time, Journey.fare_amount).where(
                Journey.bus_id.in_(bus_ids), Journey.status == "completed",
                Journey.exit_time >= t_start, Journey.exit_time < t_end)
        ):
            h = ts.astimezone(LOCAL_TZ).hour
            if h in hourly:
                hourly[h] += money(amount or 0)
        for ts, amount, count in db.execute(
            select(CashTicket.issued_at, CashTicket.fare_amount, CashTicket.passenger_count).where(
                CashTicket.bus_id.in_(bus_ids), CashTicket.issued_at >= t_start, CashTicket.issued_at < t_end)
        ):
            h = ts.astimezone(LOCAL_TZ).hour
            if h in hourly:
                hourly[h] += money(amount) * count
    now_h = datetime.now(LOCAL_TZ).hour

    def label(h: int) -> str:
        return f"{h % 12 or 12}{'a' if h < 12 else 'p'}"

    return {
        "todayTotal": whole(today_total),
        "comparisonPct": pct,
        "bars": [
            {"label": label(h), "amount": whole(v), **({"highlight": True} if h == now_h else {})}
            for h, v in hourly.items()
        ],
    }


def owner_active_buses(db: Session, owner: BusOwner) -> dict:
    start, end = local_day_bounds(today_local())
    buses = db.scalars(select(Bus).where(Bus.owner_id == owner.id).order_by(Bus.plate_number)).all()
    out = []
    for bus in buses:
        boarded = db.scalar(select(func.count(Journey.id)).where(
            Journey.bus_id == bus.id, Journey.entry_time >= start, Journey.entry_time < end)) or 0
        cash_pax = db.scalar(select(func.coalesce(func.sum(CashTicket.passenger_count), 0)).where(
            CashTicket.bus_id == bus.id, CashTicket.issued_at >= start, CashTicket.issued_at < end)) or 0
        open_now = db.scalar(select(func.count(Journey.id)).where(
            Journey.bus_id == bus.id, Journey.status.in_(("initiated", "in_progress")))) or 0
        revenue = _digital_revenue(db, [bus.id], start, end) + _cash_revenue(db, [bus.id], start, end)
        if bus.status in {"inactive", "suspended", "rejected"}:
            status = "maintenance"
        elif bus.status == "active" and open_now:
            status = "in-transit"
        else:
            status = "idle"
        route_label = (f"Route {bus.route.route_code} · {bus.route.name}" if bus.route
                       else "No route assigned")
        if bus.status == "pending":
            route_label += " (awaiting approval)"
        passengers = int(boarded) + int(cash_pax)
        out.append({
            "id": str(bus.id),
            "plate": bus.plate_number,
            "route": route_label,
            "passengersToday": passengers or None,
            "status": status,
            "revenueToday": whole(revenue) or None,
        })
    return {"buses": out}


def owner_transactions(db: Session, owner: BusOwner, date_from: date | None, date_to: date | None,
                       bus_id: int | None) -> dict:
    """FR-24: journeys and cash tickets for the fleet, filterable by date and bus."""
    bus_ids = _owner_bus_ids(db, owner, bus_id)
    start, end, d_from, d_to = parse_range(date_from, date_to)
    rows: list[dict] = []
    if bus_ids:
        journeys = db.scalars(
            select(Journey).where(Journey.bus_id.in_(bus_ids), Journey.entry_time >= start,
                                  Journey.entry_time < end).order_by(Journey.entry_time.desc())
        ).all()
        tickets = db.scalars(
            select(CashTicket).where(CashTicket.bus_id.in_(bus_ids), CashTicket.issued_at >= start,
                                     CashTicket.issued_at < end).order_by(CashTicket.issued_at.desc())
        ).all()
        names = _stage_names(db, {j.entry_stage_id for j in journeys}
                             | {j.exit_stage_id for j in journeys if j.exit_stage_id}
                             | {t.from_stage_id for t in tickets} | {t.to_stage_id for t in tickets})
        for j in journeys:
            rows.append({
                "type": "DIGITAL",
                "reference": j.receipt.receipt_number if j.receipt else f"J-{j.id}",
                "occurred_at": iso(j.exit_time or j.entry_time),
                "bus": j.bus.plate_number,
                "route": j.route.route_code,
                "from": names.get(j.entry_stage_id, ""),
                "to": names.get(j.exit_stage_id, "") if j.exit_stage_id else "",
                "passengers": 1,
                "amount": whole(j.fare_amount) if j.status == "completed" else 0,
                "held": whole(j.hold_amount) if j.status in ("in_progress", "initiated", "exception") else 0,
                "status": JOURNEY_STATUS_LABEL[j.status],
            })
        for t in tickets:
            rows.append({
                "type": "CASH",
                "reference": f"C-{t.id}",
                "occurred_at": iso(t.issued_at),
                "bus": t.bus.plate_number,
                "route": t.route.route_code,
                "from": names.get(t.from_stage_id, ""),
                "to": names.get(t.to_stage_id, ""),
                "passengers": t.passenger_count,
                "amount": whole(money(t.fare_amount) * t.passenger_count),
                "held": 0,
                "status": "RECORDED",
            })
    rows.sort(key=lambda r: r["occurred_at"] or "", reverse=True)
    digital = sum(r["amount"] for r in rows if r["type"] == "DIGITAL")
    cash = sum(r["amount"] for r in rows if r["type"] == "CASH")
    return {
        "date_from": d_from.isoformat(),
        "date_to": d_to.isoformat(),
        "bus_id": bus_id,
        "totals": {
            "digital_fares": digital,
            "cash_fares": cash,
            "total_revenue": digital + cash,
            "journeys": sum(1 for r in rows if r["type"] == "DIGITAL"),
            "cash_tickets": sum(1 for r in rows if r["type"] == "CASH"),
            "open_journeys": sum(1 for r in rows if r["status"] == "IN PROGRESS"),
            "exceptions": sum(1 for r in rows if r["status"] == "EXCEPTION"),
            "held_amount": sum(r["held"] for r in rows),
        },
        "rows": rows,
    }


def rows_to_csv(rows: list[dict], columns: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: _csv_safe(row.get(k)) for k in columns})
    return buf.getvalue()


def _csv_safe(value: object) -> object:
    # Neutralise spreadsheet formula injection.
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@"}:
        return "'" + value
    return value


def settlement_periods(period: str, anchor: date | None) -> tuple[date, date]:
    anchor = anchor or today_local()
    if period == "weekly":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6)
    if period == "monthly":
        start = anchor.replace(day=1)
        nxt = (start + timedelta(days=32)).replace(day=1)
        return start, nxt - timedelta(days=1)
    raise AppError(422, "period must be weekly or monthly.")


def owner_settlement_summary(db: Session, owner: BusOwner, period: str, anchor: date | None,
                             bus_id: int | None = None) -> dict:
    """FR-25: per-bus totals of digital fares, cash fares, refunds and open holds."""
    d_from, d_to = settlement_periods(period, anchor)
    start, _ = local_day_bounds(d_from)
    _, end = local_day_bounds(d_to)
    bus_ids = _owner_bus_ids(db, owner, bus_id)
    buses = db.scalars(select(Bus).where(Bus.id.in_(bus_ids)).order_by(Bus.plate_number)).all() if bus_ids else []
    per_bus = []
    for bus in buses:
        digital = _digital_revenue(db, [bus.id], start, end)
        cash = _cash_revenue(db, [bus.id], start, end)
        refunds = money(db.scalar(
            select(func.coalesce(func.sum(ExceptionCase.refund_amount), 0))
            .join(Journey, Journey.id == ExceptionCase.journey_id)
            .where(Journey.bus_id == bus.id, ExceptionCase.status == "resolved",
                   ExceptionCase.resolved_at >= start, ExceptionCase.resolved_at < end)
        ))
        journeys = db.scalar(select(func.count(Journey.id)).where(
            Journey.bus_id == bus.id, Journey.status == "completed",
            Journey.exit_time >= start, Journey.exit_time < end)) or 0
        cash_pax = db.scalar(select(func.coalesce(func.sum(CashTicket.passenger_count), 0)).where(
            CashTicket.bus_id == bus.id, CashTicket.issued_at >= start, CashTicket.issued_at < end)) or 0
        open_holds = money(db.scalar(select(func.coalesce(func.sum(Journey.hold_amount), 0)).where(
            Journey.bus_id == bus.id, Journey.status.in_(("initiated", "in_progress", "exception")))))
        open_count = db.scalar(select(func.count(Journey.id)).where(
            Journey.bus_id == bus.id, Journey.status.in_(("initiated", "in_progress", "exception")))) or 0
        per_bus.append({
            "bus_id": bus.id,
            "plate": bus.plate_number,
            "route": bus.route.route_code if bus.route else None,
            "digital_fares": whole(digital),
            "cash_fares": whole(cash),
            "refunds": whole(refunds),
            "total_revenue": whole(digital + cash - refunds),
            "digital_journeys": int(journeys),
            "cash_passengers": int(cash_pax),
            "open_journeys": int(open_count),
            "open_hold_amount": whole(open_holds),
        })
    keys = ["digital_fares", "cash_fares", "refunds", "total_revenue", "digital_journeys",
            "cash_passengers", "open_journeys", "open_hold_amount"]
    return {
        "period": period,
        "date_from": d_from.isoformat(),
        "date_to": d_to.isoformat(),
        "business_name": owner.business_name,
        "totals": {k: sum(b[k] for b in per_bus) for k in keys},
        "buses": per_bus,
        "generated_at": iso(datetime.now(timezone.utc)),
    }


# ===================================================================== conductor


def conductor_daily_summary(db: Session, crew: CrewMember, bus: Bus) -> dict:
    start, end = local_day_bounds(today_local())
    digital_amount = _digital_revenue(db, [bus.id], start, end)
    digital_count = db.scalar(select(func.count(Journey.id)).where(
        Journey.bus_id == bus.id, Journey.status == "completed",
        Journey.exit_time >= start, Journey.exit_time < end)) or 0
    boarded = db.scalar(select(func.count(Journey.id)).where(
        Journey.bus_id == bus.id, Journey.entry_time >= start, Journey.entry_time < end)) or 0
    cash_amount = money(db.scalar(
        select(func.coalesce(func.sum(CashTicket.fare_amount * CashTicket.passenger_count), 0)).where(
            CashTicket.conductor_id == crew.id, CashTicket.issued_at >= start, CashTicket.issued_at < end)))
    cash_count = db.scalar(select(func.count(CashTicket.id)).where(
        CashTicket.conductor_id == crew.id, CashTicket.issued_at >= start, CashTicket.issued_at < end)) or 0
    cash_pax = db.scalar(select(func.coalesce(func.sum(CashTicket.passenger_count), 0)).where(
        CashTicket.conductor_id == crew.id, CashTicket.issued_at >= start, CashTicket.issued_at < end)) or 0
    open_now = db.scalar(select(func.count(Journey.id)).where(
        Journey.bus_id == bus.id, Journey.status.in_(("initiated", "in_progress")))) or 0
    return {
        "date": today_local().isoformat(),
        "digital_fares": whole(digital_amount),
        "digital_journeys": int(digital_count),
        "cash_fares": whole(cash_amount),
        "cash_tickets": int(cash_count),
        "passengers": int(boarded) + int(cash_pax),
        "open_journeys": int(open_now),
    }


def conductor_recent_activity(db: Session, crew: CrewMember, bus: Bus, limit: int = 20) -> list[dict]:
    start, end = local_day_bounds(today_local())
    journeys = db.scalars(select(Journey).where(
        Journey.bus_id == bus.id, Journey.entry_time >= start - timedelta(hours=12)
    ).order_by(Journey.updated_at.desc()).limit(limit)).all()
    tickets = db.scalars(select(CashTicket).where(
        CashTicket.conductor_id == crew.id, CashTicket.issued_at >= start
    ).order_by(CashTicket.issued_at.desc()).limit(limit)).all()
    names = _stage_names(db, {j.entry_stage_id for j in journeys}
                         | {j.exit_stage_id for j in journeys if j.exit_stage_id}
                         | {t.from_stage_id for t in tickets} | {t.to_stage_id for t in tickets})
    items = [{
        "type": "DIGITAL",
        "id": f"J-{j.id}",
        "title": "Digital fare" if j.status == "completed" else "Passenger on board",
        "detail": f"{names.get(j.entry_stage_id, '')} → {names.get(j.exit_stage_id, '…') if j.exit_stage_id else '…'}"
                  f" · {j.entry_method.replace('_', ' ')}",
        "amount": whole(j.fare_amount) if j.fare_amount is not None else None,
        "status": JOURNEY_STATUS_LABEL[j.status],
        "occurred_at": iso(j.exit_time or j.entry_time),
    } for j in journeys]
    items += [{
        "type": "CASH",
        "id": f"C-{t.id}",
        "title": "Cash ticket",
        "detail": f"{names.get(t.from_stage_id, '')} → {names.get(t.to_stage_id, '')} · {t.passenger_count} pax",
        "amount": whole(money(t.fare_amount) * t.passenger_count),
        "status": "RECORDED",
        "occurred_at": iso(t.issued_at),
    } for t in tickets]
    items.sort(key=lambda i: i["occurred_at"] or "", reverse=True)
    return items[:limit]


# ===================================================================== admin


def admin_oversight(db: Session, date_from: date | None, date_to: date | None) -> dict:
    """FR-30: registrations, transactions, notification failures and exceptions."""
    start, end, d_from, d_to = parse_range(date_from, date_to)
    reg_rows = db.execute(
        select(User.role, func.count(User.id)).where(User.created_at >= start, User.created_at < end)
        .group_by(User.role)
    ).all()
    totals_by_role = dict(db.execute(select(User.role, func.count(User.id)).group_by(User.role)).all())
    tx_rows = dict(db.execute(
        select(WalletTransaction.type, func.coalesce(func.sum(WalletTransaction.amount), 0))
        .where(WalletTransaction.created_at >= start, WalletTransaction.created_at < end)
        .group_by(WalletTransaction.type)
    ).all())
    tx_counts = dict(db.execute(
        select(WalletTransaction.type, func.count(WalletTransaction.id))
        .where(WalletTransaction.created_at >= start, WalletTransaction.created_at < end)
        .group_by(WalletTransaction.type)
    ).all())
    cash = money(db.scalar(select(func.coalesce(func.sum(CashTicket.fare_amount * CashTicket.passenger_count), 0))
                           .where(CashTicket.issued_at >= start, CashTicket.issued_at < end)))
    journeys_by_status = dict(db.execute(
        select(Journey.status, func.count(Journey.id))
        .where(Journey.entry_time >= start, Journey.entry_time < end).group_by(Journey.status)
    ).all())
    exceptions_open = dict(db.execute(
        select(ExceptionCase.case_type, func.count(ExceptionCase.id))
        .where(ExceptionCase.status == "open").group_by(ExceptionCase.case_type)
    ).all())
    emails = dict(db.execute(
        select(EmailNotification.status, func.count(EmailNotification.id))
        .where(EmailNotification.created_at >= start, EmailNotification.created_at < end)
        .group_by(EmailNotification.status)
    ).all())
    failed_topups = db.scalar(select(func.count(Topup.id)).where(
        Topup.created_at >= start, Topup.created_at < end,
        Topup.status.in_(("failed", "cancelled", "expired")))) or 0
    pending = {
        "owners": db.scalar(select(func.count(BusOwner.id)).where(BusOwner.status == "pending")) or 0,
        "buses": db.scalar(select(func.count(Bus.id)).where(Bus.status == "pending")) or 0,
    }
    daily = []
    day = d_from
    while day <= d_to and len(daily) < 92:
        s, e = local_day_bounds(day)
        fares_sum = db.scalar(select(func.coalesce(func.sum(Journey.fare_amount), 0)).where(
            Journey.status == "completed", Journey.exit_time >= s, Journey.exit_time < e))
        daily.append({"date": day.isoformat(), "digital_fares": whole(fares_sum)})
        day += timedelta(days=1)
    return {
        "date_from": d_from.isoformat(),
        "date_to": d_to.isoformat(),
        "registrations": {
            "in_period": {role: int(c) for role, c in reg_rows},
            "total_by_role": {role: int(c) for role, c in totals_by_role.items()},
        },
        "pending_approvals": pending,
        "transactions": {
            "top_ups": whole(tx_rows.get("topup")),
            "top_up_count": int(tx_counts.get("topup", 0)),
            "digital_fares": whole(tx_rows.get("fare")),
            "fare_count": int(tx_counts.get("fare", 0)),
            "refunds": whole(tx_rows.get("refund")),
            "cash_fares": whole(cash),
            "failed_top_ups": int(failed_topups),
        },
        "journeys": {k: int(v) for k, v in journeys_by_status.items()},
        "exceptions_open": {k: int(v) for k, v in exceptions_open.items()},
        "notifications": {k: int(v) for k, v in emails.items()},
        "daily": daily,
        "generated_at": iso(datetime.now(timezone.utc)),
    }


def admin_transactions(db: Session, page: int, page_size: int, tx_type: str | None,
                       date_from: date | None, date_to: date | None) -> dict:
    start, end, _, _ = parse_range(date_from, date_to)
    stmt = select(WalletTransaction).where(WalletTransaction.created_at >= start,
                                           WalletTransaction.created_at < end)
    if tx_type:
        stmt = stmt.where(WalletTransaction.type == tx_type)
    rows = db.scalars(stmt.order_by(WalletTransaction.created_at.desc())
                      .offset((page - 1) * page_size).limit(page_size + 1)).all()
    has_more = len(rows) > page_size
    items = [{
        "id": r.id,
        "reference": str(r.reference),
        "wallet_id": r.wallet_id,
        "journey_id": r.journey_id,
        "type": r.type,
        "amount": float(r.amount),
        "balance_after": float(r.balance_after),
        "description": r.description,
        "created_at": iso(r.created_at),
    } for r in rows[:page_size]]
    return _page(items, page, page_size, has_more)

