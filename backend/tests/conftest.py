"""Pytest fixtures: a disposable PostgreSQL database, API client and sample data.

Set ``TAPRIDE_TEST_DATABASE_URL`` to an empty, disposable database, e.g.

    TAPRIDE_TEST_DATABASE_URL=postgresql://tapride:pw@localhost:5432/tapride_test pytest

Tests that need the database are skipped when it is not set.
"""

from __future__ import annotations

import base64
import os
import secrets
import sys
from collections.abc import Iterator
from datetime import date, timedelta

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TEST_DB = os.environ.get("TAPRIDE_TEST_DATABASE_URL")

# Configure the app for tests before anything imports config.
os.environ["APP_ENV"] = "test"
os.environ["OTP_DEV_ECHO"] = "true"
os.environ["JWT_SECRET"] = secrets.token_urlsafe(32)
os.environ["QR_SECRET"] = secrets.token_urlsafe(32)
os.environ["PII_ENCRYPTION_KEY"] = base64.b64encode(secrets.token_bytes(32)).decode()
os.environ["MAINTENANCE_INTERVAL_SECONDS"] = "0"
for var in ("STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "BREVO_API_KEY", "EMAIL_SENDER_ADDRESS",
            "PAYOUT_WEBHOOK_SECRET"):
    os.environ[var] = ""
if TEST_DB:
    os.environ["DATABASE_URL"] = TEST_DB

PASSWORD = "Passw0rd-test"


def pytest_collection_modifyitems(config, items):
    if TEST_DB:
        return
    skip = pytest.mark.skip(reason="TAPRIDE_TEST_DATABASE_URL is not set")
    for item in items:
        if "db" in item.fixturenames or "client" in item.fixturenames:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def _schema() -> Iterator[None]:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    from config import _parse_url

    engine = create_engine(_parse_url(TEST_DB))
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    engine.dispose()
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture()
def db(_schema) -> Iterator:
    from sqlalchemy import text

    from database import get_engine, get_session_factory

    with get_engine().begin() as conn:
        tables = conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'"
        )).scalars().all()
        conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db):
    from fastapi.testclient import TestClient

    from main import app

    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------- helpers


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def login(client, mobile: str, password: str = PASSWORD) -> str:
    r = client.post("/api/v1/auth/login", json={"identifier": mobile, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def register_passenger(client, mobile: str, nic: str, name: str = "Kamal Silva",
                       email: str | None = None) -> str:
    r = client.post("/api/v1/auth/register", json={
        "full_name": name, "mobile": mobile, "nic": nic, "email": email, "password": PASSWORD})
    assert r.status_code == 201, r.text
    otp = r.json()["dev_otp"]
    r = client.post("/api/v1/auth/verify-otp", json={"mobile": mobile, "code": otp})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def world(client, db):
    """Admin, approved owner with an active bus on a 4-stage route, a conductor,
    a driver and a passenger with Rs. 1,000."""
    from models import Bus, BusOwner, CrewAssignment, CrewMember, Passenger, Route, RouteStage
    from services import accounts, fares, wallet as wallet_svc

    admin = accounts.build_user(db, role="admin", full_name="Admin One", mobile="0700000001",
                                nic=None, email="admin@example.com", password=PASSWORD, status="active")
    route = Route(route_code="T-1", name="Alpha - Delta", origin="Alpha", destination="Delta")
    db.add(route)
    db.flush()
    stages = []
    for i, name in enumerate(["Alpha", "Bravo", "Charlie", "Delta"], start=1):
        s = RouteStage(route_id=route.id, stage_order=i, name=name)
        db.add(s)
        stages.append(s)
    db.flush()
    table = {(0, 1): 50, (0, 2): 120, (0, 3): 200, (1, 2): 60, (1, 3): 150, (2, 3): 80}
    for (a, b), amount in table.items():
        fares.set_fare(db, admin, route, stages[a].id, stages[b].id, amount)
        fares.set_fare(db, admin, route, stages[b].id, stages[a].id, amount)

    owner_user = accounts.build_user(db, role="owner", full_name="Owner One", mobile="0711000001",
                                     nic="197112345678", email="owner@example.com", password=PASSWORD,
                                     status="active")
    owner = BusOwner(user_id=owner_user.id, business_name="Alpha Transport", brn="PV-1", status="approved")
    db.add(owner)
    db.flush()
    bus = Bus(owner_id=owner.id, plate_number="NB-1111", chassis_number="CHASSIS-1", route_id=route.id,
              seat_capacity=50, status="active")
    bus2 = Bus(owner_id=owner.id, plate_number="NB-2222", chassis_number="CHASSIS-2", route_id=route.id,
               seat_capacity=50, status="active")
    db.add_all([bus, bus2])
    db.flush()
    crew_users = {}
    for role, mobile, nic, b in (("conductor", "0722000010", "198500000101", bus),
                                 ("driver", "0722000011", "198500000111", bus),
                                 ("conductor", "0722000020", "198500000202", bus2)):
        u = accounts.build_user(db, role=role, full_name=f"{role.title()} {mobile[-2:]}", mobile=mobile,
                                nic=nic, email=None, password=PASSWORD, status="active")
        c = CrewMember(user_id=u.id, owner_id=owner.id, crew_role=role,
                       license_number="B1234567" if role == "driver" else None)
        db.add(c)
        db.flush()
        db.add(CrewAssignment(crew_id=c.id, bus_id=b.id, assigned_from=date.today() - timedelta(days=1)))
        crew_users[mobile] = c
    pax_user = accounts.build_user(db, role="passenger", full_name="Nimal Perera", mobile="0760000001",
                                   nic="199512345678", email="nimal@example.com", password=PASSWORD,
                                   status="active")
    pax = Passenger(user_id=pax_user.id)
    db.add(pax)
    db.flush()
    wallet = wallet_svc.create_wallet(db, pax)
    wallet_svc.credit(db, wallet, wallet_svc.money(1000), "adjustment", description="test funds")
    db.commit()
    return {
        "route": route, "stages": stages, "bus": bus, "bus2": bus2, "owner": owner,
        "passenger": pax, "wallet_id": wallet.id,
        "admin_token": login(client, "0700000001"),
        "owner_token": login(client, "0711000001"),
        "conductor_token": login(client, "0722000010"),
        "conductor2_token": login(client, "0722000020"),
        "driver_token": login(client, "0722000011"),
        "pax_token": login(client, "0760000001"),
    }


def bus_qr(client, conductor_token: str, stage_id: int, kind: str) -> str:
    r = client.put("/api/v1/conductor/current-stage", json={"stage_id": stage_id}, headers=auth(conductor_token))
    assert r.status_code == 200, r.text
    r = client.get(f"/api/v1/conductor/bus-qr/{kind}", headers=auth(conductor_token))
    assert r.status_code == 200, r.text
    return r.json()["token"]


def wallet_state(client, token: str) -> dict:
    r = client.get("/api/v1/passenger/wallet", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()
