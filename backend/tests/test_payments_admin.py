"""Stripe top-up (mocked gateway), Brevo status, reports, settings and audit (FR-4, FR-20..FR-35)."""

from __future__ import annotations

import hashlib
import hmac
import json
import time

import httpx
import pytest

from conftest import auth


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body)

    def json(self):
        return self._body


@pytest.fixture()
def stripe_on(monkeypatch):
    from config import get_settings

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy_for_unit_tests")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_unit_test")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("STRIPE_SECRET_KEY")
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET")
    get_settings.cache_clear()


def test_topup_unavailable_without_stripe_config(client, world):
    r = client.post("/api/v1/passenger/topups", headers=auth(world["pax_token"]), json={"amount": 500})
    assert r.status_code == 503
    assert client.get("/api/v1/passenger/wallet", headers=auth(world["pax_token"])).json()["balance"] == 1000


def test_topup_amount_limits(client, world, stripe_on):
    r = client.post("/api/v1/passenger/topups", headers=auth(world["pax_token"]), json={"amount": 50})
    assert r.status_code == 422


def test_topup_credited_only_after_paid_confirmation(client, world, stripe_on, monkeypatch):
    calls = []
    state = {"payment_status": "unpaid", "status": "open"}

    def fake_request(method, url, data=None, auth=None, timeout=None):
        calls.append((method, url))
        if method == "POST" and url.endswith("/v1/checkout/sessions"):
            assert data["line_items[0][price_data][unit_amount]"] == "50000"
            return _Resp(200, {"id": "cs_test_123", "url": "https://checkout.stripe.test/cs_test_123"})
        if method == "GET":
            return _Resp(200, {"id": "cs_test_123", "amount_total": 50000, "currency": "lkr",
                               "payment_intent": "pi_test", **state})
        return _Resp(200, {})

    monkeypatch.setattr(httpx, "request", fake_request)
    r = client.post("/api/v1/passenger/topups", headers=auth(world["pax_token"]), json={"amount": 500})
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    assert r.json()["checkout_url"].startswith("https://")

    # Returning before payment does not credit
    r = client.post(f"/api/v1/passenger/topups/{ref}/confirm", headers=auth(world["pax_token"]))
    assert r.json()["status"] == "pending" and r.json()["wallet"]["balance"] == 1000

    state["payment_status"] = "paid"
    state["status"] = "complete"
    r = client.post(f"/api/v1/passenger/topups/{ref}/confirm", headers=auth(world["pax_token"]))
    assert r.json()["status"] == "completed" and r.json()["wallet"]["balance"] == 1500
    # Idempotent
    r = client.post(f"/api/v1/passenger/topups/{ref}/confirm", headers=auth(world["pax_token"]))
    assert r.json()["wallet"]["balance"] == 1500

    # A replayed webhook for the same session must not double-credit
    event = {"type": "checkout.session.completed", "data": {"object": {
        "id": "cs_test_123", "metadata": {"topup_reference": ref}, "payment_status": "paid",
        "amount_total": 50000, "currency": "lkr"}}}
    payload = json.dumps(event).encode()
    ts = int(time.time())
    sig = hmac.new(b"whsec_unit_test", f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    r = client.post("/api/v1/payments/stripe/webhook", content=payload,
                    headers={"Stripe-Signature": f"t={ts},v1={sig}", "content-type": "application/json"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/passenger/wallet", headers=auth(world["pax_token"])).json()["balance"] == 1500


def test_webhook_credit_and_bad_signature(client, world, stripe_on, monkeypatch):
    monkeypatch.setattr(httpx, "request", lambda *a, **k: _Resp(200, {"id": "cs_test_w", "url": "https://x"}))
    ref = client.post("/api/v1/passenger/topups", headers=auth(world["pax_token"]), json={"amount": 300}).json()["reference"]
    event = {"type": "checkout.session.completed", "data": {"object": {
        "id": "cs_test_w", "metadata": {"topup_reference": ref}, "payment_status": "paid",
        "amount_total": 30000, "currency": "lkr"}}}
    payload = json.dumps(event).encode()
    ts = int(time.time())
    r = client.post("/api/v1/payments/stripe/webhook", content=payload,
                    headers={"Stripe-Signature": f"t={ts},v1={'0' * 64}"})
    assert r.status_code == 400
    assert client.get("/api/v1/passenger/wallet", headers=auth(world["pax_token"])).json()["balance"] == 1000
    sig = hmac.new(b"whsec_unit_test", f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    r = client.post("/api/v1/payments/stripe/webhook", content=payload, headers={"Stripe-Signature": f"t={ts},v1={sig}"})
    assert r.status_code == 200
    assert client.get("/api/v1/passenger/wallet", headers=auth(world["pax_token"])).json()["balance"] == 1300


def test_amount_mismatch_never_credits(client, world, stripe_on, monkeypatch):
    def fake(method, url, data=None, auth=None, timeout=None):
        if method == "POST":
            return _Resp(200, {"id": "cs_test_m", "url": "https://x"})
        return _Resp(200, {"id": "cs_test_m", "payment_status": "paid", "amount_total": 100, "currency": "lkr"})

    monkeypatch.setattr(httpx, "request", fake)
    ref = client.post("/api/v1/passenger/topups", headers=auth(world["pax_token"]), json={"amount": 300}).json()["reference"]
    r = client.post(f"/api/v1/passenger/topups/{ref}/confirm", headers=auth(world["pax_token"]))
    assert r.json()["status"] == "failed" and r.json()["wallet"]["balance"] == 1000


def test_email_status_without_brevo_and_on_failure(client, world, db, monkeypatch):
    from sqlalchemy import select

    from config import get_settings
    from models import EmailNotification, User
    from services import notifications

    user = db.scalar(select(User).where(User.email == "nimal@example.com"))
    note = notifications.queue_email(db, user, "test", "Hello", "<p>x</p>")
    db.commit()
    assert notifications.deliver(note.id) == "not_configured"

    monkeypatch.setenv("BREVO_API_KEY", "xkeysib-test")
    monkeypatch.setenv("EMAIL_SENDER_ADDRESS", "sender@example.com")
    get_settings.cache_clear()
    try:
        monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(401, {"message": "unauthorized"}))
        assert notifications.deliver(note.id) == "failed"
        monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(201, {"messageId": "m1"}))
        assert notifications.deliver(note.id) == "sent"
    finally:
        monkeypatch.delenv("BREVO_API_KEY")
        monkeypatch.delenv("EMAIL_SENDER_ADDRESS")
        get_settings.cache_clear()
    db.expire_all()
    assert db.get(EmailNotification, note.id).status == "sent"


def _one_trip(client, world):
    from conftest import bus_qr

    t = bus_qr(client, world["conductor_token"], world["stages"][0].id, "entry")
    client.post("/api/v1/passenger/journeys/entry", headers=auth(world["pax_token"]), json={"qr_token": t})
    t = bus_qr(client, world["conductor_token"], world["stages"][2].id, "exit")
    client.post("/api/v1/passenger/journeys/exit", headers=auth(world["pax_token"]), json={"qr_token": t})


def test_owner_reports_use_real_journeys(client, world):
    _one_trip(client, world)
    s = client.get("/api/v1/owner/dashboard/summary", headers=auth(world["owner_token"]))
    assert s.status_code == 200, s.text
    r = client.get("/api/v1/owner/reports/transactions", headers=auth(world["owner_token"]))
    assert r.status_code == 200, r.text
    csv = client.get("/api/v1/owner/reports/transactions?format=csv", headers=auth(world["owner_token"]))
    assert csv.status_code == 200 and "text/csv" in csv.headers["content-type"]
    assert "120" in csv.text
    st = client.get("/api/v1/owner/reports/settlement?period=weekly", headers=auth(world["owner_token"]))
    assert st.status_code == 200, st.text
    assert "120" in st.text
    assert client.get("/api/v1/owner/dashboard/revenue", headers=auth(world["owner_token"])).status_code == 200
    assert client.get("/api/v1/owner/dashboard/active-buses", headers=auth(world["owner_token"])).status_code == 200


def test_owner_cannot_see_other_owners_bus(client, world, db):
    from models import Bus, BusOwner
    from services import accounts

    u = accounts.build_user(db, role="owner", full_name="Other", mobile="0711000009", nic="197199999999",
                            email=None, password="Passw0rd-test", status="active")
    o = BusOwner(user_id=u.id, business_name="Other", brn="PV-OTH", status="approved")
    db.add(o)
    db.flush()
    other_bus = Bus(owner_id=o.id, plate_number="NB-0000", chassis_number="X", seat_capacity=30, status="active")
    db.add(other_bus)
    db.commit()
    r = client.patch(f"/api/v1/owner/buses/{other_bus.id}", headers=auth(world["owner_token"]), json={"seat_capacity": 10})
    assert r.status_code == 404


def test_admin_oversight_settings_and_audit(client, world):
    _one_trip(client, world)
    o = client.get("/api/v1/admin/oversight", headers=auth(world["admin_token"]))
    assert o.status_code == 200, o.text
    s = client.get("/api/v1/admin/settings", headers=auth(world["admin_token"])).json()
    s["operational"]["openJourneyTimeoutHours"] = 4
    r = client.put("/api/v1/admin/settings", headers=auth(world["admin_token"]), json=s)
    assert r.status_code == 200, r.text
    bad = json.loads(json.dumps(s))
    bad["general"]["currency"] = "USD"
    assert client.put("/api/v1/admin/settings", headers=auth(world["admin_token"]), json=bad).status_code == 422
    logs = client.get("/api/v1/admin/audit-logs", headers=auth(world["admin_token"]))
    assert logs.status_code == 200
    assert "settings" in logs.text
    tx = client.get("/api/v1/admin/transactions", headers=auth(world["admin_token"]))
    assert tx.status_code == 200


def test_admin_route_stage_management(client, world):
    h = auth(world["admin_token"])
    r = client.post("/api/v1/admin/routes", headers=h, json={"route_code": "T-2", "name": "Echo - Fox"})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    client.post(f"/api/v1/admin/routes/{rid}/stages", headers=h, json={"name": "Echo"})
    b = client.post(f"/api/v1/admin/routes/{rid}/stages", headers=h, json={"name": "Fox"}).json()
    stages = {s["name"]: s["id"] for s in b["stages"]}
    sa, sb = stages["Echo"], stages["Fox"]
    r = client.put(f"/api/v1/admin/routes/{rid}/fares", headers=h, json={"entry_stage_id": sa, "exit_stage_id": sb, "fare": 90})
    assert r.status_code == 200, r.text
    r = client.patch(f"/api/v1/admin/routes/{rid}", headers=h, json={"max_fare_override": 150})
    assert r.status_code == 200, r.text
    routes = client.get("/api/v1/routes").json()
    assert any(x["route_code"] == "T-2" for x in (routes["items"] if isinstance(routes, dict) else routes))


def test_crew_creation_returns_temporary_password_and_forces_change(client, world):
    r = client.post("/api/v1/owner/crew", headers=auth(world["owner_token"]), json={
        "full_name": "New Conductor", "mobile": "0722000099", "nic": "199099999999", "role": "conductor"})
    assert r.status_code == 201, r.text
    temp = r.json()["temporary_password"]
    login_r = client.post("/api/v1/auth/login", json={"identifier": "0722000099", "password": temp})
    assert login_r.status_code == 200
    token = login_r.json()["access_token"]
    assert login_r.json().get("must_change_password") or login_r.json()["user"]["must_change_password"]
    assert client.get("/api/v1/conductor/dashboard", headers=auth(token)).status_code == 403
