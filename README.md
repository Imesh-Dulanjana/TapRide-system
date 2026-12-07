# TapRide – Digital Wallet and Bus Management System

TapRide is a Progressive Web Application (PWA) providing a stored-value digital
wallet and QR-based fare collection for private buses in Sri Lanka.

**Course:** EER4189 – Software Design in Group · The Open University of Sri Lanka (OUSL)

> **Updated specification – online-only.** Offline synchronisation (SRS FR-15 to
> FR-19) has been removed. Scans, top-ups and cash tickets are recorded only when
> the server confirms them. When the device is offline the app says so, saves
> nothing and queues nothing. If a passenger's phone can't scan, the fallbacks
> are a conductor scanning the passenger's wallet QR, NIC + pass key, printed
> static QR codes, and manual cash tickets.

## Features by role

| Role | What they can do |
| --- | --- |
| Passenger | Register with mobile OTP; sign in; wallet with available and held balance; Stripe (test-mode) top-up; scan Entry QR (maximum-fare hold) and Exit QR (fare charged, rest released); journey history; digital receipts; fare disputes; wallet QR and NIC pass key for conductor help |
| Conductor | Set the current stage; show the rolling Entry/Exit QR; assist by scanning a passenger's wallet QR or by NIC + pass key; record cash tickets; see today's activity |
| Driver | Today's bus, route, stages and assignment history |
| Bus owner | Register as an operator (admin approval); register buses; print static QR codes; create and assign crew; transaction reports with CSV export; weekly/monthly settlement summary |
| Administrator | Approve operators and buses; manage routes, stages and versioned fare tables; manage users; resolve exceptions (missed exit, disputes, missing fares); view transactions; owner payouts and tax report (TAP-98); email log with retry; system settings and audit log |

Public pages: landing page and route/fare transparency (`/routes`).

## Technology

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS 4, React Router, jsQR (camera QR scanning), installable PWA (manifest + service worker that caches static assets only).
- **Backend:** Python, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL (psycopg 3).
- **Security:** bcrypt password and pass-key hashes; JWT (HS256) with role-based access control; AES-256-GCM encryption of NIC, mobile and email with HMAC blind indexes; HMAC-signed, expiring QR tokens with replay protection; audit log.
- **Integrations:** Stripe Checkout (test mode) for top-ups; Brevo for transactional email.

```text
 React PWA (frontend/) ──HTTPS/JSON──► FastAPI (backend/) ──► PostgreSQL
                                           │
                                           ├──► Stripe Checkout (test mode) + webhook
                                           └──► Brevo transactional email
```

## Running locally

Prerequisites: Python 3.12, Node.js 20+ and PostgreSQL 15+ (CI uses Python 3.12, Node.js 22 and PostgreSQL 16).

### 1. Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # fill in DATABASE_URL and generate the secrets
alembic upgrade head
python manage.py seed       # optional development data; prints a generated password once
uvicorn main:app --reload --port 8000
```

Full details, including Stripe and Brevo setup, are in [`backend/README.md`](backend/README.md).

### 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env.local  # VITE_API_BASE_URL=http://localhost:8000
npm run dev                 # http://localhost:5173
```

`npm run build && npm run preview` serves the production build on port 4173, with
the service worker active. Add that origin to `CORS_ORIGINS` in `backend/.env`.

### 3. Tests

```bash
cd backend
TAPRIDE_TEST_DATABASE_URL=postgresql+psycopg://<user>:<password>@localhost:5432/tapride_test \
    python -m pytest tests -q
cd ../frontend && npm run lint && npm test && npm run build
```

## Documentation

- [`docs/API.md`](docs/API.md): REST endpoints by role (the live OpenAPI UI is at `http://localhost:8000/docs`)
- [`docs/database/schema.md`](docs/database/schema.md) and [`schema.sql`](docs/database/schema.sql): database design
- [`docs/SCOPE_CHANGE.md`](docs/SCOPE_CHANGE.md): why offline sync (FR-15 to FR-19) was removed
- [`docs/testing/NFR_RESULTS.md`](docs/testing/NFR_RESULTS.md): performance and security test results
- [`docs/user-guides/`](docs/user-guides/README.md): quick-start guide for each role
- `docs/TAP-84…`, `docs/TAP-92…`, `docs/TAP-96…`: sprint API contracts (implemented)

## Team (Group 04)

| Member | Main areas |
| --- | --- |
| Manuka Ilangasinghe (Team Lead) | Database and security foundation, CI, owner/admin pages, documentation, release |
| Dinara Thareen | App layout and login, wallet and payments, state management, frontend tests, user guides |
| K.G.I.K Dulanjana | QR journey and fare engine, conductor/driver API, passenger pages |
| N.O.K Perera | Owner/admin API, scan and conductor pages, FAQ, Docker, testing and traceability |

## Branch workflow

The repository keeps only four long-lived branches: `main`, `dev`, `stage` and `prod`.

1. Work is done on a short-lived `feature/*`, `test/*` or `docs/*` branch created from `dev`.
2. The branch is merged into `dev` through a pull request. CI must pass and another member reviews it. The branch is deleted after the merge.
3. When `dev` is stable it is merged into `main`.
4. `main` is merged into `stage`, where the system test is run.
5. The tested version is merged into `prod` and tagged `v1.0.0`.

## Secrets

No credentials are committed. `backend/.env` and `frontend/.env*` are git-ignored;
only the `.env.example` files with placeholders are tracked. Stripe must use test
keys (`sk_test_…`); live keys are rejected.
