# TapRide REST API

Base URL: `http://localhost:8000` (set `VITE_API_BASE_URL` in the frontend). All
endpoints are under `/api/v1`. The interactive OpenAPI documentation is served by
the backend at **`/docs`** (Swagger UI) and **`/openapi.json`**; it is the
authoritative reference for request and response bodies.

## Conventions

- **Auth:** `Authorization: Bearer <JWT>` from `POST /api/v1/auth/login`
  (HS256; passengers 24 h, staff 8 h). Changing or resetting a password revokes
  older tokens. A role check runs on every endpoint (RBAC): calling another
  role's endpoint returns `403`.
- **Money:** whole LKR integers in requests and responses.
- **Errors:** `{"detail": "<message>"}` with a suitable status: `400/422`
  validation, `401` not signed in, `402` insufficient balance, `403` role,
  `404`, `409` conflict (replayed QR, journey already open, duplicate dispute),
  `429` pass-key lockout, `503` an external service is not configured.
- **Online-only:** there are no sync or batch-upload endpoints. A request that
  does not reach the server changes nothing; the client shows an offline error.
- **QR tokens:** `TR1.<payload>.<HMAC signature>`. Bus dynamic QR codes expire
  after about 60 s; passenger wallet QR codes after 30 s and are single-use.

## Endpoints

### System

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Root |
| GET | `/health` | Health Check |
| GET | `/health/db` | Report PostgreSQL connectivity without leaking connection details. |

### Authentication — role: Public / any signed-in user

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/auth/login` | Sign in with mobile number (or email) and password; returns a JWT (FR-2). |
| GET | `/api/v1/auth/me` | Me |
| POST | `/api/v1/auth/password/change` | Change Password |
| POST | `/api/v1/auth/password/forgot` | Forgot Password |
| POST | `/api/v1/auth/password/reset` | Reset Password |
| POST | `/api/v1/auth/refresh` | Issue a fresh token while the session is active (inactivity-based expiry). |
| POST | `/api/v1/auth/register` | Create a passenger account and send a mobile OTP (FR-1). |
| POST | `/api/v1/auth/register/owner` | Create a bus owner (operator) account pending admin approval (FR-26). |
| POST | `/api/v1/auth/resend-otp` | Resend Otp |
| POST | `/api/v1/auth/verify-otp` | Verify the mobile OTP, activate the account and create the wallet (FR-1, FR-3). |

### Passenger — role: passenger

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/passenger/journeys` | Journeys |
| GET | `/api/v1/passenger/journeys/active` | Active Journey |
| POST | `/api/v1/passenger/journeys/entry` | FR-9/FR-10 (UC-02): scan the bus Entry QR, open the journey and hold the maximum fare. |
| POST | `/api/v1/passenger/journeys/exit` | FR-11/FR-12 (UC-03): scan the Exit QR, settle the actual fare and release the remainder. |
| GET | `/api/v1/passenger/journeys/{journey_id}` | Journey Detail |
| POST | `/api/v1/passenger/journeys/{journey_id}/dispute` | FR-33: raise a fare dispute for administrator review. |
| GET | `/api/v1/passenger/journeys/{journey_id}/receipt` | FR-7: digital receipt for a completed journey. |
| PUT | `/api/v1/passenger/pass-key` | Set the 4-6 digit pass key used with the NIC fallback (fallback 4). |
| POST | `/api/v1/passenger/scan/preview` | Decode a bus QR so the app can show the bus/route and ask for a stage when needed. |
| GET | `/api/v1/passenger/topups` | List Topups |
| POST | `/api/v1/passenger/topups` | FR-4: start a Stripe Checkout (test mode) top-up. Balance changes only after payment is confirmed. |
| POST | `/api/v1/passenger/topups/{reference}/confirm` | Check the payment status with Stripe after returning from Checkout. |
| GET | `/api/v1/passenger/transactions` | FR-6 / TAP-96: wallet transaction history with optional date filter. |
| GET | `/api/v1/passenger/wallet` | FR-5: balance, held balance and available balance. |
| POST | `/api/v1/passenger/wallet-qr` | Rolling 30-second wallet QR for conductor-assisted scanning (FR-13). |
| GET | `/api/v1/passenger/wallet/summary` | TAP-96 wallet summary. |

### Conductor & driver — role: conductor (driver: `/driver/*`)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/conductor/activity` | Conductor Activity |
| POST | `/api/v1/conductor/assist/pass-key` | Fallback 4: identify the passenger by NIC + personal pass key when QR is unavailable. |
| POST | `/api/v1/conductor/assist/qr` | FR-13 (UC-04): scan the passenger's wallet QR to record entry or close the journey. |
| GET | `/api/v1/conductor/bus-qr/{kind}` | FR-8: time-limited dynamic Entry/Exit QR for the bus display (refresh before ``expires_at``). |
| POST | `/api/v1/conductor/cash-tickets` | FR-31 (UC-06): record a manual cash ticket. Repeating the same client_reference is harmless. |
| PUT | `/api/v1/conductor/current-stage` | Mark the stage the bus is at; encoded in the dynamic Entry/Exit QR codes. |
| GET | `/api/v1/conductor/dashboard` | Conductor Dashboard |
| GET | `/api/v1/conductor/fare` | Lookup Fare |
| GET | `/api/v1/conductor/open-journeys` | Open Journeys |
| GET | `/api/v1/driver/dashboard` | Driver: view assigned bus and trip information. |

### Bus owner — role: owner (approved for fleet changes)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/owner/assignments` | FR-23: assign a conductor or driver to a bus for a date range / named trip. |
| POST | `/api/v1/owner/assignments/{assignment_id}/end` | End Assignment |
| GET | `/api/v1/owner/buses` | FR-21: fleet view with status and assignment details. |
| POST | `/api/v1/owner/buses` | FR-20: register a bus; it becomes usable after admin approval. |
| PATCH | `/api/v1/owner/buses/{bus_id}` | Update Bus |
| POST | `/api/v1/owner/buses/{bus_id}/static-qr/regenerate` | Invalidate previously printed codes (e.g. a sticker was copied or damaged). |
| GET | `/api/v1/owner/buses/{bus_id}/static-qr/{kind}.svg` | FR-32: printable static Entry/Exit QR for display inside the bus. |
| GET | `/api/v1/owner/crew` | List Crew |
| POST | `/api/v1/owner/crew` | FR-22: create a conductor/driver account with a one-time temporary password. |
| POST | `/api/v1/owner/crew/{crew_id}/reset-password` | Reset Crew Password |
| GET | `/api/v1/owner/dashboard/active-buses` | Dashboard Active Buses |
| GET | `/api/v1/owner/dashboard/revenue` | Dashboard Revenue |
| GET | `/api/v1/owner/dashboard/summary` | Dashboard Summary |
| GET | `/api/v1/owner/reports/settlement` | FR-25: weekly/monthly settlement summary per bus. |
| GET | `/api/v1/owner/reports/transactions` | FR-24: journeys, fares, open journeys and cash tickets (web table + CSV). |
| GET | `/api/v1/owner/routes` | Routes For Registration |

### Administrator — role: admin

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/admin/audit-logs` | Audit Logs |
| GET | `/api/v1/admin/buses` | List Buses |
| POST | `/api/v1/admin/buses/{bus_id}/review` | Review Bus |
| GET | `/api/v1/admin/exceptions` | List Exceptions |
| POST | `/api/v1/admin/exceptions/{case_id}/resolve` | Resolve Exception |
| GET | `/api/v1/admin/notifications` | List Notifications |
| POST | `/api/v1/admin/notifications/{notification_id}/retry` | Retry Notification |
| GET | `/api/v1/admin/oversight` | Oversight |
| GET | `/api/v1/admin/owners` | List Owners |
| POST | `/api/v1/admin/owners/{owner_id}/review` | Review Owner |
| GET | `/api/v1/admin/owners/{owner_id}/settlement` | Owner Settlement |
| GET | `/api/v1/admin/routes` | List Routes |
| POST | `/api/v1/admin/routes` | Create Route |
| GET | `/api/v1/admin/routes/{route_id}` | Get Route |
| PATCH | `/api/v1/admin/routes/{route_id}` | Update Route |
| GET | `/api/v1/admin/routes/{route_id}/fare-history` | Fare History |
| PUT | `/api/v1/admin/routes/{route_id}/fares` | Set Fare |
| POST | `/api/v1/admin/routes/{route_id}/fares/remove` | Remove Fare |
| POST | `/api/v1/admin/routes/{route_id}/stages` | Add Stage |
| DELETE | `/api/v1/admin/routes/{route_id}/stages/{stage_id}` | Remove a stage that has never been used; otherwise deactivate it instead. |
| PATCH | `/api/v1/admin/routes/{route_id}/stages/{stage_id}` | Update Stage |
| GET | `/api/v1/admin/settings` | Get Settings |
| PUT | `/api/v1/admin/settings` | Put Settings |
| POST | `/api/v1/admin/settlements/disburse` | Disburse |
| GET | `/api/v1/admin/settlements/tax-report` | Tax Report |
| GET | `/api/v1/admin/transactions` | Transactions |
| GET | `/api/v1/admin/users` | List Users |
| POST | `/api/v1/admin/users/{user_id}/reset-password` | FR-29: issue a one-time temporary password (shown once to the administrator). |
| POST | `/api/v1/admin/users/{user_id}/status` | Set User Status |

### Public — role: Public

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/routes` | Objective 11: route and stage-based fare transparency for passengers. |
| GET | `/api/v1/routes/{route_id}` | Public Route |
| POST | `/api/v1/webhooks/payout-status` | TAP-98: payout gateway status callback, authenticated with a shared secret. |

### Webhooks (not shown in `/docs`)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/payments/stripe/webhook` | Stripe `checkout.session.*` events. The `Stripe-Signature` header is verified with `STRIPE_WEBHOOK_SECRET`; replayed events never credit twice. |
| POST | `/api/v1/webhooks/payout-status` | TAP-98 payout provider status callback, HMAC-verified with `PAYOUT_WEBHOOK_SECRET`. |

