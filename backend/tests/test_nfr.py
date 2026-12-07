"""Non-functional checks (SRS 4.1.1 performance, 4.1.5 security) for TAP-139.

These run with the normal test suite. The timings are printed so they can be
copied into docs/testing/NFR_RESULTS.md (run: python -m pytest tests/test_nfr.py -q -s).
"""

from __future__ import annotations

import time

from conftest import PASSWORD, auth, bus_qr

QR_LIMIT_SECONDS = 2.0  # target: a QR scan is validated in under 2 seconds


def _timed(call):
    start = time.perf_counter()
    response = call()
    return response, time.perf_counter() - start


def test_qr_entry_and_exit_validated_quickly(client, world):
    entry_qr = bus_qr(client, world["conductor_token"], world["stages"][0].id, "entry")
    r, entry_s = _timed(lambda: client.post("/api/v1/passenger/journeys/entry",
                                            headers=auth(world["pax_token"]), json={"qr_token": entry_qr}))
    assert r.status_code == 201, r.text

    exit_qr = bus_qr(client, world["conductor_token"], world["stages"][2].id, "exit")
    r, exit_s = _timed(lambda: client.post("/api/v1/passenger/journeys/exit",
                                           headers=auth(world["pax_token"]), json={"qr_token": exit_qr}))
    assert r.status_code == 200, r.text

    print(f"\n[NFR] QR entry validation: {entry_s * 1000:.0f} ms, exit validation: {exit_s * 1000:.0f} ms")
    assert entry_s < QR_LIMIT_SECONDS
    assert exit_s < QR_LIMIT_SECONDS


def test_sql_injection_in_login_is_rejected(client, world):
    for attempt in ("' OR '1'='1", "0760000001' --", "'; DROP TABLE users; --"):
        r = client.post("/api/v1/auth/login", json={"identifier": attempt, "password": "' OR '1'='1"})
        assert r.status_code in (400, 401, 422), (attempt, r.status_code)
    # The users table is still there and the real passenger can still sign in
    r = client.post("/api/v1/auth/login", json={"identifier": "0760000001", "password": PASSWORD})
    assert r.status_code == 200, r.text


def test_sql_injection_in_admin_search_returns_no_rows(client, world):
    r = client.get("/api/v1/admin/users", params={"q": "' OR '1'='1"}, headers=auth(world["admin_token"]))
    assert r.status_code == 200, r.text
    assert r.json()["items"] == []


def test_role_based_access_control(client, world):
    admin_only = "/api/v1/admin/users"
    assert client.get(admin_only).status_code == 401  # no token
    for role in ("pax_token", "conductor_token", "driver_token", "owner_token"):
        assert client.get(admin_only, headers=auth(world[role])).status_code == 403, role
    assert client.get(admin_only, headers=auth(world["admin_token"])).status_code == 200

    # A passenger cannot use conductor or owner endpoints
    assert client.get("/api/v1/conductor/bus-qr/entry", headers=auth(world["pax_token"])).status_code == 403
    assert client.get("/api/v1/owner/buses", headers=auth(world["pax_token"])).status_code == 403


def test_invalid_token_rejected(client, world):
    r = client.get("/api/v1/passenger/wallet", headers=auth(world["pax_token"] + "x"))
    assert r.status_code == 401
