# TapRide Backend

FastAPI + SQLAlchemy 2 + Alembic service for the TapRide digital wallet and bus
management system. PostgreSQL is required. The system is **online-only**:
offline synchronisation was removed by the updated specification.

## Requirements

- Python 3.12 (the version used by CI)
- PostgreSQL 15+ (tested on 17)

## Setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then fill in the values
```

Generate the three secrets (`JWT_SECRET`, `QR_SECRET`, `PII_ENCRYPTION_KEY`) with
the commands shown in `.env.example`. `.env` is git-ignored: never commit it.
If `PII_ENCRYPTION_KEY` is lost, encrypted NIC, mobile and email values cannot be
read again.

Create the database and apply the schema:

```bash
createdb tapride                   # or: CREATE DATABASE tapride OWNER tapride;
alembic upgrade head
```

Create an administrator, and optionally load development sample data. `seed` only
runs against an empty database and prints a generated password once.

```bash
python manage.py create-admin --name "System Admin" --mobile 0700000001
python manage.py seed
```

## Run

```bash
uvicorn main:app --reload --port 8000
```

- `GET /health`: process health.
- `GET /health/db`: PostgreSQL connectivity (`503` when unavailable; never leaks the DSN).
- `GET /docs`: OpenAPI UI. A summary of every endpoint is in [`../docs/API.md`](../docs/API.md).

A background task runs every `MAINTENANCE_INTERVAL_SECONDS`. It moves journeys
left open longer than the configured timeout (6 h by default) to **Exception**;
an administrator then charges a chosen stage or releases the hold. It never
charges automatically. The same jobs can be run by hand:

```bash
python manage.py flag-stale        # flag over-time open journeys
python manage.py expire-nonces     # delete used/expired wallet-QR nonces
```

## External services

### Stripe (test mode only, FR-4)

1. Put a **test** secret key (`sk_test_…`) in `STRIPE_SECRET_KEY`. Live keys are refused.
2. Forward webhooks with the Stripe CLI and copy the printed `whsec_…` into `STRIPE_WEBHOOK_SECRET`:
   ```bash
   stripe listen --forward-to localhost:8000/api/v1/payments/stripe/webhook
   ```
3. Set `FRONTEND_BASE_URL` to where the PWA runs.

A wallet is credited only after a signature-verified `checkout.session.completed`
webhook, or a server-side session lookup by `POST /passenger/topups/{ref}/confirm`
that reports `payment_status=paid` with a matching amount and currency. The
return URL is never trusted. Without a key, top-up endpoints return `503`.

### Brevo email (FR-34, FR-35)

Set `BREVO_API_KEY` and a sender verified in Brevo (`EMAIL_SENDER_ADDRESS`).
Receipt and account-alert emails are logged in `email_notifications` with status
`queued`, `sent`, `failed`, `not_configured` (no key) or `no_recipient`.
Administrators can retry failed emails.

### OTP / SMS

The SRS names no SMS gateway, so OTPs are written to the API log. With
`OTP_DEV_ECHO=true` (ignored when `APP_ENV=production`) the code is also returned
in the API response for demos.

## Tests

The tests run against a **disposable** PostgreSQL database. It is dropped and
re-migrated at the start of every run.

```bash
createdb tapride_test
TAPRIDE_TEST_DATABASE_URL=postgresql+psycopg://tapride:<password>@localhost:5432/tapride_test \
    python -m pytest tests -q
```

Without `TAPRIDE_TEST_DATABASE_URL`, the database tests are skipped. Stripe and
Brevo are exercised with mocked HTTP responses; no real external calls are made.

## Layout

| Path | Contents |
| --- | --- |
| `main.py` | App factory, CORS, error handlers, maintenance loop |
| `config.py` | Settings from environment / `.env` |
| `database.py` | Engine, sessions, health check |
| `models.py` | SQLAlchemy models (see `../docs/database/schema.md`) |
| `security.py` | bcrypt, JWT, AES-GCM PII encryption, blind indexes |
| `deps.py` | Auth and role dependencies (RBAC) |
| `routers/` | `auth`, `passenger`, `crew` (conductor/driver), `owner`, `admin`, `public` |
| `services/` | Business logic: wallet, journeys, fares, QR, payments, email, reports, settlements |
| `migrations/` | Alembic migrations |
| `manage.py` | CLI: `create-admin`, `seed`, `flag-stale`, `archive`, `expire-nonces` |
| `tests/` | pytest suite |
