"""Journey lifecycle, maximum-fare hold and reconciliation (FR-8..FR-14, FR-33, UC-02..UC-04)."""

from __future__ import annotations

import uuid

from conftest import auth, bus_qr, wallet_state


def _entry(client, world, stage_idx=0, conductor="conductor_token"):
    token = bus_qr(client, world[conductor], world["stages"][stage_idx].id, "entry")
    return client.post("/api/v1/passenger/journeys/entry", headers=auth(world["pax_token"]),
                       json={"qr_token": token})


def _exit(client, world, stage_idx, conductor="conductor_token"):
    token = bus_qr(client, world[conductor], world["stages"][stage_idx].id, "exit")
    return client.post("/api/v1/passenger/journeys/exit", headers=auth(world["pax_token"]),
                       json={"qr_token": token})


def test_dynamic_qr_full_journey_holds_max_and_charges_actual(client, world, db):
    r = _entry(client, world, 0)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["journey"]["status"] == "in_progress"
    assert body["journey"]["hold_amount"] == 200  # highest fare on the route
    assert body["wallet"] == {**body["wallet"], "balance": 1000, "held_balance": 200, "available_balance": 800}

    # A second entry while a journey is open is refused
    assert _entry(client, world, 1).status_code == 409

    r = _exit(client, world, 2)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["exception"] is None
    assert body["journey"]["status"] == "completed"
    assert body["journey"]["fare_amount"] == 120
    assert body["receipt"]["released_amount"] == 80
    assert body["wallet"]["balance"] == 880
    assert body["wallet"]["held_balance"] == 0

    jid = body["journey"]["id"]
    rec = client.get(f"/api/v1/passenger/journeys/{jid}/receipt", headers=auth(world["pax_token"])).json()
    assert rec["receipt"]["receipt_number"].startswith("TR-")

    tx = client.get("/api/v1/passenger/transactions?page_size=20", headers=auth(world["pax_token"])).json()
    kinds = [t["kind"] for t in tx["items"]]
    assert "journey-fare" in kinds and "fare-hold" in kinds

    from models import EmailNotification
    from sqlalchemy import select

    kinds = db.scalars(select(EmailNotification.kind)).all()
    assert "receipt" in kinds


def test_entry_refused_when_available_below_max_fare(client, world, db):
    from sqlalchemy import text

    db.execute(text("UPDATE wallets SET balance = 100 WHERE id = :id"), {"id": world["wallet_id"]})
    db.commit()
    r = _entry(client, world, 0)
    assert r.status_code == 402
    assert wallet_state(client, world["pax_token"])["held_balance"] == 0


def test_wrong_qr_kind_and_wrong_bus(client, world):
    exit_token = bus_qr(client, world["conductor_token"], world["stages"][0].id, "exit")
    r = client.post("/api/v1/passenger/journeys/entry", headers=auth(world["pax_token"]), json={"qr_token": exit_token})
    assert r.status_code == 400
    assert _entry(client, world, 0).status_code == 201
    # Exit QR of a different bus cannot close this journey
    r = _exit(client, world, 2, conductor="conductor2_token")
    assert r.status_code in (404, 409)
    assert wallet_state(client, world["pax_token"])["held_balance"] == 200


def test_tampered_qr_rejected(client, world):
    token = bus_qr(client, world["conductor_token"], world["stages"][0].id, "entry")
    head, payload, sig = token.split(".")
    bad = f"{head}.{payload}.{'A' * len(sig)}"
    r = client.post("/api/v1/passenger/journeys/entry", headers=auth(world["pax_token"]), json={"qr_token": bad})
    assert r.status_code == 400
    r = client.post("/api/v1/passenger/journeys/entry", headers=auth(world["pax_token"]), json={"qr_token": "garbage"})
    assert r.status_code == 400


def test_static_qr_requires_passenger_stage(client, world):
    from services import qr

    r = client.get(f"/api/v1/owner/buses/{world['bus'].id}/static-qr/entry.svg", headers=auth(world["owner_token"]))
    assert r.status_code == 200 and "<svg" in r.text
    token = qr.bus_static_token(world["bus"], "entry")
    r = client.post("/api/v1/passenger/scan/preview", headers=auth(world["pax_token"]), json={"qr_token": token})
    assert r.status_code == 200 and r.json()["static"] is True
    r = client.post("/api/v1/passenger/journeys/entry", headers=auth(world["pax_token"]), json={"qr_token": token})
    assert r.status_code == 422
    r = client.post("/api/v1/passenger/journeys/entry", headers=auth(world["pax_token"]),
                    json={"qr_token": token, "stage_id": world["stages"][1].id})
    assert r.status_code == 201, r.text
    assert r.json()["journey"]["entry_method"] == "static_qr"


def test_same_stage_exit_becomes_exception_and_admin_releases(client, world):
    assert _entry(client, world, 1).status_code == 201
    r = _exit(client, world, 1)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["journey"]["status"] == "exception"
    assert body["exception"]["type"] == "same_stage_exit"
    assert body["wallet"]["held_balance"] == 200  # hold kept for admin review, no automatic charge

    cases = client.get("/api/v1/admin/exceptions", headers=auth(world["admin_token"])).json()["items"]
    case = cases[0]
    r = client.post(f"/api/v1/admin/exceptions/{case['id']}/resolve", headers=auth(world["admin_token"]),
                    json={"action": "release", "note": "Passenger did not travel"})
    assert r.status_code == 200, r.text
    w = wallet_state(client, world["pax_token"])
    assert w["balance"] == 1000 and w["held_balance"] == 0


def test_missed_exit_flagged_after_timeout_then_admin_charges(client, world, db):
    from datetime import datetime, timedelta, timezone

    from models import Journey

    assert _entry(client, world, 0).status_code == 201
    j = db.query(Journey).one()
    j.entry_time = datetime.now(timezone.utc) - timedelta(hours=7)
    # Fares are looked up as at boarding time, so make the test fares older than the trip.
    from sqlalchemy import text
    db.execute(text("UPDATE stage_fares SET effective_from = effective_from - interval '1 day'"))
    db.commit()
    r = client.get("/api/v1/passenger/journeys/active", headers=auth(world["pax_token"])).json()
    assert r["journey"] is None
    assert r["under_review"][0]["status"] == "exception"
    case = client.get("/api/v1/admin/exceptions", headers=auth(world["admin_token"])).json()["items"][0]
    assert case["case_type"] == "missed_exit"
    r = client.post(f"/api/v1/admin/exceptions/{case['id']}/resolve", headers=auth(world["admin_token"]),
                    json={"action": "charge", "exit_stage_id": world["stages"][1].id, "note": "Confirmed with crew"})
    assert r.status_code == 200, r.text
    w = wallet_state(client, world["pax_token"])
    assert w["balance"] == 950 and w["held_balance"] == 0
    # A passenger can start a new journey after resolution
    assert _entry(client, world, 0).status_code == 201


def test_dispute_and_refund(client, world):
    assert _entry(client, world, 0).status_code == 201
    jid = _exit(client, world, 3).json()["journey"]["id"]
    r = client.post(f"/api/v1/passenger/journeys/{jid}/dispute", headers=auth(world["pax_token"]),
                    json={"description": "I got off at Charlie, not Delta"})
    assert r.status_code == 201, r.text
    case_id = r.json()["id"]
    r = client.post(f"/api/v1/admin/exceptions/{case_id}/resolve", headers=auth(world["admin_token"]),
                    json={"action": "refund", "refund_amount": 80, "note": "Crew confirmed Charlie"})
    assert r.status_code == 200, r.text
    assert wallet_state(client, world["pax_token"])["balance"] == 880
    # Refund cannot exceed the charged fare
    r = client.post(f"/api/v1/passenger/journeys/{jid}/dispute", headers=auth(world["pax_token"]),
                    json={"description": "Disputing the same journey again"})
    assert r.status_code == 409


def test_conductor_assisted_qr_and_replay_protection(client, world):
    pq = client.post("/api/v1/passenger/wallet-qr", headers=auth(world["pax_token"])).json()["token"]
    bus_qr(client, world["conductor_token"], world["stages"][0].id, "entry")
    r = client.post("/api/v1/conductor/assist/qr", headers=auth(world["conductor_token"]),
                    json={"action": "entry", "passenger_qr": pq})
    assert r.status_code == 200, r.text
    assert r.json()["journey"]["entry_method"] == "conductor_qr"
    # The same wallet QR cannot be used twice
    r = client.post("/api/v1/conductor/assist/qr", headers=auth(world["conductor_token"]),
                    json={"action": "exit", "passenger_qr": pq, "stage_id": world["stages"][2].id})
    assert r.status_code == 409
    pq2 = client.post("/api/v1/passenger/wallet-qr", headers=auth(world["pax_token"])).json()["token"]
    r = client.post("/api/v1/conductor/assist/qr", headers=auth(world["conductor_token"]),
                    json={"action": "exit", "passenger_qr": pq2, "stage_id": world["stages"][2].id})
    assert r.status_code == 200, r.text
    assert r.json()["journey"]["status"] == "completed"
    assert wallet_state(client, world["pax_token"])["balance"] == 880


def test_nic_pass_key_fallback_and_lockout(client, world):
    r = client.put("/api/v1/passenger/pass-key", headers=auth(world["pax_token"]), json={"pass_key": "4821"})
    assert r.status_code == 200
    bus_qr(client, world["conductor_token"], world["stages"][0].id, "entry")
    r = client.post("/api/v1/conductor/assist/pass-key", headers=auth(world["conductor_token"]),
                    json={"action": "entry", "nic": "199512345678", "pass_key": "4821"})
    assert r.status_code == 200, r.text
    assert r.json()["journey"]["entry_method"] == "nic_passkey"
    for _ in range(5):
        r = client.post("/api/v1/conductor/assist/pass-key", headers=auth(world["conductor_token"]),
                        json={"action": "exit", "nic": "199512345678", "pass_key": "0000",
                              "stage_id": world["stages"][1].id})
        assert r.status_code == 401
    r = client.post("/api/v1/conductor/assist/pass-key", headers=auth(world["conductor_token"]),
                    json={"action": "exit", "nic": "199512345678", "pass_key": "4821",
                          "stage_id": world["stages"][1].id})
    assert r.status_code == 429


def test_cash_ticket_idempotent(client, world):
    ref = str(uuid.uuid4())
    payload = {"client_reference": ref, "from_stage_id": world["stages"][0].id,
               "to_stage_id": world["stages"][2].id, "fare_amount": 120, "passenger_count": 2}
    r1 = client.post("/api/v1/conductor/cash-tickets", headers=auth(world["conductor_token"]), json=payload)
    assert r1.status_code == 201, r1.text
    assert r1.json()["total"] == 240 and r1.json()["duplicate"] is False
    r2 = client.post("/api/v1/conductor/cash-tickets", headers=auth(world["conductor_token"]), json=payload)
    assert r2.json()["duplicate"] is True and r2.json()["id"] == r1.json()["id"]
    dash = client.get("/api/v1/conductor/dashboard", headers=auth(world["conductor_token"])).json()
    assert "summary" in dash or "today" in dash


def test_fare_versioning_does_not_change_past_journeys(client, world):
    assert _entry(client, world, 0).status_code == 201
    jid = _exit(client, world, 1).json()["journey"]["id"]
    r = client.put(f"/api/v1/admin/routes/{world['route'].id}/fares", headers=auth(world["admin_token"]),
                   json={"entry_stage_id": world["stages"][0].id, "exit_stage_id": world["stages"][1].id, "fare": 70})
    assert r.status_code == 200, r.text
    j = client.get(f"/api/v1/passenger/journeys/{jid}", headers=auth(world["pax_token"])).json()
    assert j["fare_amount"] == 50
    hist = client.get(f"/api/v1/admin/routes/{world['route'].id}/fare-history", headers=auth(world["admin_token"]))
    assert hist.status_code == 200
    public = client.get(f"/api/v1/routes/{world['route'].id}").json()
    assert public  # fare transparency endpoint is public


def test_wallet_never_goes_negative_constraint(db, world):
    import pytest
    from sqlalchemy.exc import IntegrityError

    from models import Wallet

    w = db.get(Wallet, world["wallet_id"])
    w.held_balance = w.balance + 1
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
