# TapRide database schema (PostgreSQL, online-only)

The schema is created by the Alembic migration
`backend/migrations/versions/0001_initial_online_only_schema.py`
(`cd backend && alembic upgrade head`). [`schema.sql`](schema.sql) is the same DDL,
generated with `alembic upgrade head --sql`, for reading and review.

**Updated specification:** offline synchronisation (FR-15 – FR-19) was removed.
There is no `journey_events` table, no `pending_sync` journey state, and no
sync, queue or retry columns. Every scan, top-up and ticket is written only when
the server confirms it.

## Conventions

- Money is stored as `NUMERIC(12,2)` in LKR and sent over the API as whole rupees.
- Timestamps are `TIMESTAMPTZ` (UTC). Reports group by the Asia/Colombo business day.
- PII (NIC, mobile number, email) is encrypted with AES-256-GCM. Each value has an
  HMAC-SHA256 "blind index" column (`*_hash`), so uniqueness and lookups work
  without decrypting.
- Passwords and conductor-assist pass keys are stored only as bcrypt hashes.
- Status values are enforced with `CHECK` constraints. Invariants are enforced in
  the database as well as in code: balance ≥ 0, held ≤ balance, one open journey
  per passenger, one current fare per stage pair.

## Tables

| Area | Table | Purpose | SRS |
| --- | --- | --- | --- |
| Identity | `users` | All accounts: role, status, bcrypt hash, encrypted mobile/email + blind indexes, `token_version` for JWT revocation, `must_change_password` | FR-1, FR-2, FR-29 |
| | `passengers` | Encrypted NIC + blind index, bcrypt pass key, failed-attempt lockout | FR-1, FR-13 |
| | `bus_owners` | Business details and approval status (`pending/approved/rejected/suspended`) | FR-26 |
| | `crew_members` | Conductors and drivers created by an owner; a driver needs a licence number | FR-22 |
| | `otp_codes` | Hashed OTPs for registration and password reset, with expiry and attempt count | FR-1, FR-2 |
| Wallet | `wallets` | `balance`, `held_balance` (available = balance − held) | FR-3, FR-5 |
| | `wallet_transactions` | Immutable ledger: `topup`, `fare`, `hold`, `hold_release`, `refund`, `adjustment`, each with `balance_after`/`held_after` | FR-6, FR-12 |
| | `wallet_holds` | Maximum-fare hold per journey (`active → captured/released`) | FR-10, FR-12 |
| | `topups` | Stripe Checkout sessions (`pending → completed/failed/cancelled/expired`). Credited only after a verified webhook or a server-side session lookup | FR-4 |
| Routes & fares | `routes` | Route code/name/status, optional `max_fare_override` | FR-27 |
| | `route_stages` | Ordered stages of a route | FR-27 |
| | `stage_fares` | Versioned fare per (entry, exit) stage pair with `effective_from/to`. Journeys use the fare in force at boarding | FR-28 |
| Fleet | `buses` | Plate, chassis, route, capacity, status, current stage (set by the conductor), static-QR version | FR-8, FR-20, FR-21, FR-32 |
| | `crew_assignments` | Crew ↔ bus with date range and shift | FR-23 |
| Journeys | `journeys` | Entry/exit stage, time and method, hold amount, fare charged, status | FR-7 – FR-14 |
| | `receipts` | Digital receipt number per completed journey | FR-7, FR-34 |
| | `exception_cases` | `missed_exit`, `fare_dispute`, `fare_unavailable`, `same_stage_exit`, with admin resolution (charge / release / refund / reject) | FR-33 |
| | `cash_tickets` | Manual cash tickets; `client_reference` makes a retried submission idempotent | FR-31 |
| | `qr_nonces` | Single-use nonces for passenger wallet QR codes (replay protection) | FR-13 |
| Ops | `settlements` | TAP-98 payout batches with commission/levy and provider status | FR-25 |
| | `email_notifications` | Brevo email log: `queued/sent/failed/not_configured/no_recipient` | FR-34, FR-35 |
| | `system_settings` | Single-row JSON settings (admin settings page) | TAP-92 |
| | `audit_logs` | Who did what to which entity, with before/after details | TAP-92, FR-29 |

## Journey lifecycle

```text
            entry scan (hold = max fare)
 (none) ───────────────────────────────► in_progress
                                             │
          exit scan, fare found ─────────────┼──► completed   (fare captured, rest released)
          exit at boarding stage ────────────┼──► exception   (same_stage_exit)
          no fare for the stage pair ────────┼──► exception   (fare_unavailable)
          still open after the timeout (6 h) ┴──► exception   (missed_exit)

 exception ── admin: charge a chosen stage / release the hold ──► completed
 completed ── passenger dispute ─► exception case ─► admin refund or reject
```

There is no automatic charge for a missed exit: the hold stays until an
administrator resolves the case. The `initiated` state exists only inside the
entry transaction.

## Key relationships

- `users` 1–1 `passengers` / `bus_owners` / `crew_members` (by role)
- `passengers` 1–1 `wallets` 1–N `wallet_transactions`, `wallet_holds`, `topups`
- `bus_owners` 1–N `buses`, `crew_members`; `buses` N–1 `routes`
- `routes` 1–N `route_stages`, `stage_fares`
- `journeys` N–1 `passengers`, `buses`, `routes`, entry/exit `route_stages`; 1–0..1 `receipts`; 1–N `exception_cases`

## Indexes worth knowing

| Index | Why |
| --- | --- |
| `uq_journey_open_per_passenger` (partial) | A passenger can have only one open journey |
| `uq_stage_fare_current` (partial) | Only one current fare per stage pair |
| `uq_exception_open_per_journey` (partial) | One open case of each type per journey |
| `idx_wallet_tx_wallet_time` | Transaction history and statements |
| `idx_journeys_bus_time`, `idx_cash_tickets_bus_time` | Conductor dashboard and owner reports |
| `idx_email_status` | Admin notification log and retries |
