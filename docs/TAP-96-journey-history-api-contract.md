# TAP-96 Journey History API Contract

Passenger wallet summary, transaction history and journey history for the
History screen (`/journey-history`).

## Conventions

- **Base URL:** `VITE_API_BASE_URL` (for example `http://localhost:8000`), then `/api/v1`.
- **Auth:** every request carries the passenger JWT as
  `Authorization: Bearer <token>`. The backend resolves the passenger from the
  JWT claims — the passenger id is never sent in the path or query string.
- **Money:** integer LKR (no decimal minor units). The client only formats for display.
- **Timestamps:** ISO-8601 with timezone, e.g. `2026-08-29T11:18:00+05:30`.
  The client converts them for display.
- **Ordering:** newest first (`occurred_at` / `updated_at` descending).
- **Errors:** FastAPI format `{"detail": "..."}` with the matching HTTP status.
  - `401` — missing/expired session. The client shows a "session expired" message.
  - `403` — the account may not read this passenger's data.
  - `422` — invalid query parameters.
  - `5xx` — unexpected server failure. The client shows the error state with retry.

## Endpoints

### 1. GET /api/v1/passenger/wallet/summary

Wallet ledger totals for the authenticated passenger. The client displays these
values as-is and never derives the balance from transaction rows.

Response `200`:

```json
{
  "current_balance": 2398,
  "total_top_ups": 5000,
  "total_journey_fares": 2602,
  "updated_at": "2026-08-29T11:18:00+05:30"
}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `current_balance` | integer | Spendable balance including all ledger effects. |
| `total_top_ups` | integer | Lifetime top-ups credited to the wallet. |
| `total_journey_fares` | integer | Lifetime journey fares debited. |
| `updated_at` | string (ISO-8601) | When the ledger totals were last recalculated. |

### 2. GET /api/v1/passenger/transactions?page=1&page_size=5

Paginated wallet transactions, newest first. Includes top-ups, journey fares,
released holds, refunds and pending offline transactions.

Response `200`:

```json
{
  "items": [
    {
      "id": "txn_01J9Z3K4",
      "kind": "journey-fare",
      "title": "Journey Fare",
      "subtitle": "Route 138 · Colombo Fort → Kaduwela",
      "occurred_at": "2026-08-29T11:18:00+05:30",
      "amount": 52,
      "direction": "debit",
      "status": "COMPLETED",
      "has_receipt": true
    },
    {
      "id": "txn_41",
      "kind": "fare-hold",
      "title": "Maximum-Fare Hold",
      "subtitle": "Maximum-fare hold placed at boarding",
      "occurred_at": "2026-08-28T20:35:00+05:30",
      "amount": 295,
      "direction": "debit",
      "status": "ON HOLD",
      "has_receipt": false,
      "journey_id": 12,
      "balance_after": 1000
    }
  ],
  "page": 1,
  "page_size": 5,
  "has_more": true,
  "next_page": 2
}
```

| Field | Type | Notes |
| --- | --- | --- |
| `kind` | enum | `top-up`, `journey-fare`, `fare-hold`, `hold-released`, `refund`, `adjustment` |
| `direction` | enum | `credit`, `debit` |
| `status` | enum | Transactions: `COMPLETED`, `REFUNDED`, `ON HOLD` (hold still active). Journeys: `IN PROGRESS`, `COMPLETED`, `EXCEPTION` |
| `amount` | integer | Integer LKR. |
| `journey_id` | integer or null | Links fare, hold and release entries to `/passenger/journeys/{id}`. |
| `has_receipt` | boolean | Whether a digital receipt exists for this transaction. |

### 3. GET /api/v1/passenger/journeys?page=1&page_size=5

Paginated completed/pending journeys, newest first.

Response `200`:

```json
{
  "items": [
    {
      "id": "journey_01J9Z3K6",
      "route_number": "Route 138",
      "from": "Colombo Fort",
      "to": "Kaduwela",
      "occurred_at": "2026-08-29T11:18:00+05:30",
      "fare": 52,
      "status": "COMPLETED",
      "has_receipt": true
    }
  ],
  "page": 1,
  "page_size": 5,
  "has_more": false,
  "next_page": null
}
```

`status` is `IN PROGRESS`, `COMPLETED` or `EXCEPTION`. `has_receipt` is true once
the journey has a digital receipt (`GET /api/v1/passenger/journeys/{id}/receipt`).

## Pagination

- `page` starts at 1. `page_size` defaults to 5.
- The client loads the first page on mount and appends subsequent pages.
- `has_more` and `next_page` are authoritative; `next_page` is `null` when there
  is nothing more. The client hides "Load More" when `has_more` is false.
- Page size is fixed at 5 on the client for both tabs.

## Sprint 3 integration checklist

- [x] The displayed balance comes from the backend wallet ledger summary, not from
      summing the transaction categories shown on the screen.
- [x] Refunds, released holds and ledger adjustments are applied by the backend
      before the summary and transaction list are returned.
- [x] Offline transactions were removed by the updated specification: every
      item is server-confirmed, so there is no `PENDING SYNC` status.
- [x] "View digital receipt" links to the journey receipt page.
- [ ] The header options/filter button stays disabled until the filtering
      requirements and endpoint exist.
- [x] Authenticated access is enforced by the backend (valid JWT, passenger owns
      the data). The client sends the bearer token only.
- [x] Wire `getWalletSummary`, `getTransactions` and `getJourneys` in
      `frontend/src/features/journey-history/services/journeyHistoryService.ts`
      to these endpoints (single swap point; no other file changes needed).

## Tests to add

- Empty transaction and journey histories (empty states, not blank screens).
- Large histories and pagination: multiple pages, `has_more` transitions,
  duplicate-free appends, last page hides "Load More".
- All transaction statuses (`COMPLETED`, `REFUNDED`, `ON HOLD`).
- Refunds and released holds are reflected in the balance and the list.
- Failed API requests: initial load error with retry, load-more failure with
  retry, slow responses showing loading skeletons.
- Receipt links open the receipt for completed journeys.

## Data source

The screen always calls the real backend. The mock data, `VITE_USE_MOCK` switch
and `?mock=` demo modes were removed.
