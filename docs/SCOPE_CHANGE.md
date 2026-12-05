# Scope change: offline synchronisation removed (FR-15 to FR-19)

*Decision date:* 2026-11-12
*Decided by:* Group 04 (Manuka, Dinara, Dulanjana, Perera)
*Supervisor informed:* Pending
*Jira:* TAP-127

## What was removed

| Requirement | Description | Status |
| --- | --- | --- |
| FR-15 | Offline event storage | Removed |
| FR-16 | UUIDs for offline events | Removed |
| FR-17 | Automatic sync when the connection returns | Removed |
| FR-18 | Idempotent sync processing on the server | Removed |
| FR-19 | Sync status feedback to the user | Removed |

**Related changes:**

- FR-14: the "Pending Sync" journey state was removed. Journey states are now Initiated, In Progress, Completed and Exception.
- SRS 3.1.8: the "offline for 7 days" retention rule was removed, because there is no offline data any more.

## Why we removed it

- TapRide is a web app (PWA). Wallet transactions stored in the browser (IndexedDB or localStorage) can be read, edited or copied by the user, so they cannot be trusted.
- While offline, a passenger could spend the same wallet balance more than once (double spending), and the server would only find out later when it syncs.
- Making offline payments safe needs secure hardware or cryptographically signed offline tokens, which is too large and risky for this project's time and scope.
- For a payment system, correctness of the wallet balance is more important than working without internet.

## What the system does instead

- The app is online-only. Every payment, fare hold and fare settlement is confirmed by the server before it is saved.
- When the connection is lost, the app shows an offline banner and refuses actions with the message "nothing was saved", so the user knows nothing happened.
- Conductors record cash tickets online. Each cash ticket has a unique ID, so if the request is retried it is not saved twice.
- A passenger who cannot scan the bus QR can be helped by the conductor (scan the passenger's wallet QR, or NIC + pass key).

## Impact on other parts of the project

- Removed: docs/TAP-88-offline-sync-api-contract.md (this task).
- Removed with the new frontend (TAP-110): the offline sync screen (frontend/src/features/offline-sync/ and pages/OfflineSync.tsx).
- No database table, API endpoint or background job for sync exists in the new backend.
- The Requirements Traceability Matrix (TAP-138) marks FR-15 to FR-19 as "Removed by scope change".
