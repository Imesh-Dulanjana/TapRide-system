"""TapRide management commands.

    python manage.py create-admin --name "System Admin" --mobile 0771234567 [--email a@b.lk]
    python manage.py seed [--password <pw>]     # development sample data (refused in production)
    python manage.py flag-stale                 # open journeys past timeout -> exception
    python manage.py archive [--days 90]        # archive completed journeys (read-only)
    python manage.py expire-nonces              # delete expired passenger-QR nonces

Passwords are never hard-coded: pass ``--password`` or set ``SEED_PASSWORD``;
otherwise a random password is generated and printed once.
"""

from __future__ import annotations

import argparse
import getpass
import os
import secrets
import sys
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select

from config import get_settings
from database import get_session_factory
from models import (
    Bus,
    BusOwner,
    CrewAssignment,
    CrewMember,
    Passenger,
    QrNonce,
    Route,
    RouteStage,
    User,
)
from services import accounts, audit, fares, journeys, wallet as wallet_svc


def _password(arg: str | None) -> tuple[str, bool]:
    value = arg or os.environ.get("SEED_PASSWORD")
    if value:
        return value, False
    return f"Tr{secrets.randbelow(10)}{secrets.token_urlsafe(9)}", True


def create_admin(args: argparse.Namespace) -> None:
    db = get_session_factory()()
    try:
        password = args.password or getpass.getpass("Admin password: ")
        accounts._check_password(password)  # noqa: SLF001 - reuse the shared rule
        user = accounts.build_user(db, role="admin", full_name=args.name, mobile=args.mobile, nic=args.nic,
                                   email=args.email, password=password, status="active")
        audit.record(db, None, "user.admin_created", "user", user.id, category="user-management",
                     details=f"Administrator {user.full_name} created from the command line")
        db.commit()
        print(f"Administrator created (user id {user.id}). Sign in with the mobile number and password.")
    finally:
        db.close()


# ----------------------------------------------------------------- seed data

# SAMPLE DATA ONLY. Route, stage and fare values are illustrative test data for
# the academic prototype (SRS 4.1.5 QA data) and are NOT RTSA-validated fares.
SAMPLE_ROUTES = [
    {
        "code": "NCP-01", "name": "Anuradhapura - Polonnaruwa", "origin": "Anuradhapura",
        "destination": "Polonnaruwa", "km": 101,
        "stages": [("Anuradhapura New Bus Stand", 0), ("Mihintale Junction", 12), ("Thirappane", 24),
                   ("Maradankadawala", 33), ("Habarana", 59), ("Minneriya", 75), ("Giritale", 85),
                   ("Kaduruwela (Polonnaruwa)", 101)],
    },
    {
        "code": "NCP-02", "name": "Anuradhapura - Dambulla", "origin": "Anuradhapura",
        "destination": "Dambulla", "km": 66,
        "stages": [("Anuradhapura New Bus Stand", 0), ("Thirappane", 24), ("Maradankadawala", 33),
                   ("Kekirawa", 43), ("Galewela Junction", 55), ("Dambulla", 66)],
    },
]


def _sample_fare(km: float) -> int:
    # Illustrative distance-based sample: Rs. 30 minimum, about Rs. 2.6 per km,
    # rounded to the nearest Rs. 5.
    return max(30, int(round((30 + km * 2.6) / 5.0) * 5))


def seed(args: argparse.Namespace) -> None:
    settings = get_settings()
    if settings.is_production:
        sys.exit("Refusing to seed sample data when APP_ENV=production.")
    password, generated = _password(args.password)
    accounts._check_password(password)  # noqa: SLF001
    db = get_session_factory()()
    try:
        if db.scalar(select(User.id).limit(1)):
            sys.exit("The database already has users; seed only runs on an empty database.")

        admin = accounts.build_user(db, role="admin", full_name="System Administrator", mobile="0700000001",
                                    nic="199000000001", email="admin@example.com", password=password,
                                    status="active")
        routes: list[Route] = []
        for spec in SAMPLE_ROUTES:
            route = Route(route_code=spec["code"], name=spec["name"], origin=spec["origin"],
                          destination=spec["destination"], distance_km=spec["km"], created_by=admin.id)
            db.add(route)
            db.flush()
            stages = []
            for order, (name, km) in enumerate(spec["stages"], start=1):
                stage = RouteStage(route_id=route.id, stage_order=order, name=name, distance_from_origin_km=km)
                db.add(stage)
                stages.append((stage, km))
            db.flush()
            for a, a_km in stages:
                for b, b_km in stages:
                    if a.id != b.id:
                        fares.set_fare(db, admin, route, a.id, b.id, _sample_fare(abs(b_km - a_km)))
            db.refresh(route)
            routes.append(route)

        owners_spec = [
            ("Sunil Wijesinghe", "0711000001", "197112345678", "Wijesinghe Transport", "PV-00123",
             [("NB-4521", "CHS-NB4521-A", 0, 54), ("NC-7788", "CHS-NC7788-B", 0, 49)]),
            ("Ruwan Perera", "0711000002", "198023456789", "Rajarata Express", "PV-00456",
             [("NP-1203", "CHS-NP1203-C", 1, 52), ("NP-3344", "CHS-NP3344-D", 1, 45)]),
        ]
        today = date.today()
        crew_report = []
        for idx, (name, mobile, nic, business, brn, buses) in enumerate(owners_spec):
            u = accounts.build_user(db, role="owner", full_name=name, mobile=mobile, nic=nic,
                                    email=f"owner{idx + 1}@example.com", password=password, status="active")
            owner = BusOwner(user_id=u.id, business_name=business, brn=brn, status="approved",
                             approved_by=admin.id, approved_at=datetime.now(timezone.utc))
            db.add(owner)
            db.flush()
            for b_idx, (plate, chassis, route_idx, seats) in enumerate(buses):
                route = routes[route_idx]
                bus = Bus(owner_id=owner.id, plate_number=plate, chassis_number=chassis, route_id=route.id,
                          seat_capacity=seats, status="active",
                          current_stage_id=sorted(route.stages, key=lambda s: s.stage_order)[0].id)
                db.add(bus)
                db.flush()
                n = idx * 2 + b_idx + 1
                for role, crew_name in (("conductor", f"Conductor {n}"), ("driver", f"Driver {n}")):
                    cu = accounts.build_user(
                        db, role=role, full_name=crew_name, mobile=f"07220000{n}{0 if role == 'conductor' else 1}",
                        nic=f"19850000{n:02d}{0 if role == 'conductor' else 1}{n}",
                        email=None, password=password, status="active")
                    crew = CrewMember(user_id=cu.id, owner_id=owner.id, crew_role=role,
                                      license_number=f"B{n:07d}" if role == "driver" else None)
                    db.add(crew)
                    db.flush()
                    db.add(CrewAssignment(crew_id=crew.id, bus_id=bus.id, assigned_from=today - timedelta(days=1),
                                          shift_label="06:00-14:00", assigned_by=u.id))
                    crew_report.append((role, crew_name, decrypt(cu), plate))

        passengers = []
        for i in range(1, 13):
            u = accounts.build_user(db, role="passenger", full_name=f"Test Passenger {i}",
                                    mobile=f"0760000{i:03d}", nic=f"{19950000 + i:08d}{i % 10}V"[-10:],
                                    email=f"passenger{i}@example.com", password=password, status="active")
            p = Passenger(user_id=u.id)
            db.add(p)
            db.flush()
            w = wallet_svc.create_wallet(db, p)
            if i <= 10:
                wallet_svc.credit(db, w, wallet_svc.money(1000), "adjustment",
                                  description="Seed test balance (development data only)")
            passengers.append((u, decrypt(u)))
        db.commit()

        print("Sample data created (development only; fares are illustrative, not RTSA-validated).")
        print(f"Password for every seeded account: {password}" + ("  (generated — store it now)" if generated else ""))
        print("Sign in with these mobile numbers:")
        print("  admin      0700000001")
        print("  owners     0711000001 (Wijesinghe Transport), 0711000002 (Rajarata Express)")
        for role, crew_name, mobile, plate in crew_report:
            print(f"  {role:<10} {mobile}  {crew_name} -> {plate}")
        print("  passengers 0760000001 ... 0760000012 (1-10 have Rs. 1,000 test balance)")
    finally:
        db.close()


def decrypt(user: User) -> str:
    from security import decrypt_pii

    return "0" + (decrypt_pii(user.mobile_enc) or "")[3:]


def flag_stale(_: argparse.Namespace) -> None:
    db = get_session_factory()()
    try:
        count = journeys.flag_stale_journeys(db)
        db.commit()
        print(f"{count} journeys flagged as missed-exit exceptions.")
    finally:
        db.close()


def archive(args: argparse.Namespace) -> None:
    db = get_session_factory()()
    try:
        count = journeys.archive_old_journeys(db, args.days)
        db.commit()
        print(f"{count} completed journeys archived (read-only).")
    finally:
        db.close()


def expire_nonces(_: argparse.Namespace) -> None:
    db = get_session_factory()()
    try:
        result = db.execute(delete(QrNonce).where(QrNonce.expires_at < datetime.now(timezone.utc) - timedelta(hours=1)))
        db.commit()
        print(f"{result.rowcount} expired QR nonces removed.")
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="TapRide management commands")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("create-admin", help="Create an administrator account")
    p.add_argument("--name", required=True)
    p.add_argument("--mobile", required=True)
    p.add_argument("--nic", default=None)
    p.add_argument("--email", default=None)
    p.add_argument("--password", default=None, help="Prompted when omitted")
    p.set_defaults(func=create_admin)

    p = sub.add_parser("seed", help="Load development sample data into an empty database")
    p.add_argument("--password", default=None)
    p.set_defaults(func=seed)

    sub.add_parser("flag-stale").set_defaults(func=flag_stale)
    p = sub.add_parser("archive")
    p.add_argument("--days", type=int, default=90)
    p.set_defaults(func=archive)
    sub.add_parser("expire-nonces").set_defaults(func=expire_nonces)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
