"""Registration, OTP, login, JWT and role-based access (FR-1, FR-2, FR-3, FR-27, SRS 4.1.4)."""

from __future__ import annotations

import time

import jwt
import pytest

from conftest import PASSWORD, auth, login, register_passenger


def test_passenger_registration_requires_otp_then_creates_wallet(client):
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Kamal Silva", "mobile": "077 123 4567", "nic": "199012345678", "password": PASSWORD})
    assert r.status_code == 201, r.text
    otp = r.json()["dev_otp"]
    # Not active before OTP verification
    r = client.post("/api/v1/auth/login", json={"identifier": "0771234567", "password": PASSWORD})
    assert r.status_code in (401, 403)
    r = client.post("/api/v1/auth/verify-otp", json={"mobile": "0771234567", "code": "000000" if otp != "000000" else "111111"})
    assert r.status_code == 400
    r = client.post("/api/v1/auth/verify-otp", json={"mobile": "0771234567", "code": otp})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    w = client.get("/api/v1/passenger/wallet", headers=auth(token)).json()
    assert w["balance"] == 0 and w["available_balance"] == 0


def test_duplicate_mobile_and_nic_rejected(client):
    register_passenger(client, "0771111111", "199011111111")
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Other", "mobile": "+94771111111", "nic": "199022222222", "password": PASSWORD})
    assert r.status_code == 409
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Other", "mobile": "0772222222", "nic": "199011111111", "password": PASSWORD})
    assert r.status_code == 409


def test_weak_password_and_bad_nic_rejected(client):
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Weak", "mobile": "0773333333", "nic": "199033333333", "password": "short"})
    assert r.status_code == 422
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Bad NIC", "mobile": "0773333334", "nic": "12AB", "password": PASSWORD})
    assert r.status_code == 422


def test_pii_is_encrypted_at_rest(client, db):
    from sqlalchemy import text

    register_passenger(client, "0774444444", "199044444444", email="pii@example.com")
    row = db.execute(text("SELECT mobile_enc, nic_enc, mobile_hash, password_hash FROM users")).one()
    assert "0774444444" not in row.mobile_enc and "774444444" not in row.mobile_enc
    assert "199044444444" not in row.nic_enc
    assert row.password_hash.startswith("$2")  # bcrypt


def test_login_wrong_password_and_token_claims(client, world):
    r = client.post("/api/v1/auth/login", json={"identifier": "0760000001", "password": "wrong-pass1"})
    assert r.status_code == 401
    r = client.post("/api/v1/auth/login", json={"identifier": "0760000001", "password": PASSWORD})
    body = r.json()
    claims = jwt.decode(body["access_token"], options={"verify_signature": False})
    assert claims["role"] == "passenger"
    assert claims["exp"] - claims["iat"] == 24 * 3600
    staff = jwt.decode(world["conductor_token"], options={"verify_signature": False})
    assert staff["exp"] - staff["iat"] == 8 * 3600


def test_expired_and_tampered_tokens_rejected(client, world):
    from config import get_settings

    secret = get_settings().jwt_key()
    claims = jwt.decode(world["pax_token"], secret, algorithms=["HS256"])
    claims["exp"] = int(time.time()) - 10
    expired = jwt.encode(claims, secret, algorithm="HS256")
    assert client.get("/api/v1/auth/me", headers=auth(expired)).status_code == 401
    forged = jwt.encode({**claims, "exp": int(time.time()) + 600, "role": "admin"}, "not-the-secret", algorithm="HS256")
    assert client.get("/api/v1/admin/oversight", headers=auth(forged)).status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401


@pytest.mark.parametrize("path,allowed", [
    ("/api/v1/passenger/wallet", "pax_token"),
    ("/api/v1/conductor/dashboard", "conductor_token"),
    ("/api/v1/driver/dashboard", "driver_token"),
    ("/api/v1/owner/dashboard/summary", "owner_token"),
    ("/api/v1/admin/oversight", "admin_token"),
])
def test_rbac(client, world, path, allowed):
    for name in ("pax_token", "conductor_token", "driver_token", "owner_token", "admin_token"):
        r = client.get(path, headers=auth(world[name]))
        if name == allowed:
            assert r.status_code == 200, (name, r.text)
        else:
            assert r.status_code == 403, (path, name, r.status_code)


def test_password_change_revokes_old_tokens(client, world):
    old = world["pax_token"]
    r = client.post("/api/v1/auth/password/change", headers=auth(old),
                    json={"current_password": PASSWORD, "new_password": "NewPassw0rd"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/auth/me", headers=auth(old)).status_code == 401
    login(client, "0760000001", "NewPassw0rd")


def test_password_reset_with_otp(client, world):
    r = client.post("/api/v1/auth/password/forgot", json={"mobile": "0760000001"})
    assert r.status_code == 200
    otp = r.json()["dev_otp"]
    r = client.post("/api/v1/auth/password/reset",
                    json={"mobile": "0760000001", "code": otp, "new_password": "Reset123pass"})
    assert r.status_code == 200, r.text
    login(client, "0760000001", "Reset123pass")
    # Unknown numbers get the same generic answer (no account enumeration)
    r = client.post("/api/v1/auth/password/forgot", json={"mobile": "0769999999"})
    assert r.status_code == 200


def test_suspended_user_cannot_act(client, world, db):
    from models import User

    me = client.get("/api/v1/auth/me", headers=auth(world["pax_token"])).json()
    r = client.post(f"/api/v1/admin/users/{me['id']}/status", headers=auth(world["admin_token"]),
                    json={"status": "suspended", "reason": "Test suspension"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/passenger/wallet", headers=auth(world["pax_token"])).status_code in (401, 403)
    assert db.get(User, me["id"]) is not None


def test_owner_registration_pending_until_admin_approves(client, world):
    r = client.post("/api/v1/auth/register/owner", json={
        "full_name": "New Owner", "mobile": "0715555555", "nic": "198055555555", "email": "new@example.com",
        "password": PASSWORD, "business_name": "New Lines", "brn": "PV-999"})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/auth/verify-otp", json={"mobile": "0715555555", "code": r.json()["dev_otp"]})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    r = client.post("/api/v1/owner/buses", headers=auth(token), json={
        "plate_number": "NB-9999", "chassis_number": "CH-9999", "seat_capacity": 40,
        "route_id": world["route"].id})
    assert r.status_code == 403
    owners = client.get("/api/v1/admin/owners", headers=auth(world["admin_token"])).json()["items"]
    pending = next(o for o in owners if o["business_name"] == "New Lines")
    assert pending["status"] == "pending"
    r = client.post(f"/api/v1/admin/owners/{pending['id']}/review", headers=auth(world["admin_token"]),
                    json={"decision": "approve"})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/owner/buses", headers=auth(token), json={
        "plate_number": "NB-9999", "chassis_number": "CH-9999", "seat_capacity": 40,
        "route_id": world["route"].id})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "pending"
