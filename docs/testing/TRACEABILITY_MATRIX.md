# Requirements Traceability Matrix (TAP-138)

Each functional requirement from the SRS is linked to the Jira task that built it, the code that implements it, the test that checks it and the result.
Automated tests are in `backend/tests/` (run `python -m pytest tests -q`). "Manual" means the check is done in the app during the system test on stage (Task 26), so it stays Pending until then.

Last automated run: **51 backend tests passed, 15 frontend tests passed** (7 Dec 2026, GitHub Actions CI on PR #95).

| FR | Requirement | Jira | Code location | Test case | Status | Result |
| --- | --- | --- | --- | --- | --- | --- |
| FR-1 | Passenger registration (name, mobile, NIC) with mobile OTP | TAP-109, TAP-110 | `backend/routers/auth.py`; `backend/services/accounts.py`; `frontend/src/pages/auth/AuthPage.tsx` | test_auth::test_passenger_registration_requires_otp_then_creates_wallet | Implemented | Pass |
| FR-2 | Login, JWT, 24 h passengers / 8 h staff | TAP-109, TAP-110 | `backend/routers/auth.py`; `backend/services/accounts.py`; `backend/security.py`; `frontend/src/pages/auth/AuthPage.tsx` | test_auth::test_login_wrong_password_and_token_claims, test_expired_and_tampered_tokens_rejected | Implemented | Pass |
| FR-3 | Wallet created on registration | TAP-109, TAP-110 | `backend/services/accounts.py`; `backend/services/wallet.py`; `frontend/src/pages/passenger/PassengerHome.tsx` | test_auth::test_passenger_registration_requires_otp_then_creates_wallet | Implemented | Pass |
| FR-4 | Stripe top-up (sandbox) with IDs, timestamps, status | TAP-113, TAP-114 | `backend/routers/passenger.py`; `backend/routers/public.py`; `backend/services/payments.py`; `frontend/src/pages/passenger/TopUpPage.tsx` | test_payments_admin::test_topup_credited_only_after_paid_confirmation, test_webhook_credit_and_bad_signature | Implemented (mock-tested only) | Pass |
| FR-5 | Balance, held, available in real time | TAP-113, TAP-114 | `backend/routers/passenger.py`; `backend/services/wallet.py`; `frontend/src/pages/passenger/PassengerHome.tsx` | test_journeys::test_dynamic_qr_full_journey_holds_max_and_charges_actual | Implemented | Pass |
| FR-6 | Transaction history with date filter | TAP-113, TAP-114 | `backend/routers/passenger.py`; `backend/services/reports.py`; `frontend/src/pages/JourneyHistoryPage.tsx` | Manual: History page date filter | Implemented | Pending - system test on stage (Task 26) |
| FR-7 | Digital receipt per completed journey | TAP-113, TAP-114 | `backend/routers/passenger.py`; `backend/services/journeys.py`; `frontend/src/pages/passenger/JourneyDetailPage.tsx` | test_journeys::test_dynamic_qr_full_journey_holds_max_and_charges_actual (receipt) | Implemented | Pass |
| FR-8 | Unique, time-limited bus QR; static fallback | TAP-117, TAP-118 | `backend/routers/crew.py`; `backend/routers/owner.py`; `backend/services/qr.py`; `frontend/src/pages/conductor/BusQrPage.tsx`; `frontend/src/pages/owner/FleetPage.tsx` | test_journeys::test_tampered_qr_rejected, test_static_qr_requires_passenger_stage | Implemented | Pass |
| FR-9 | Entry scan with balance check | TAP-117, TAP-118 | `backend/routers/passenger.py`; `backend/services/journeys.py`; `frontend/src/pages/passenger/ScanPage.tsx` | test_journeys::test_entry_refused_when_available_below_max_fare | Implemented | Pass |
| FR-10 | Maximum-fare hold | TAP-117, TAP-118 | `backend/services/journeys.py`; `backend/services/wallet.py`; `frontend/src/pages/passenger/ScanPage.tsx` | test_journeys::test_dynamic_qr_full_journey_holds_max_and_charges_actual | Implemented | Pass |
| FR-11 | Exit scan, fare by entry/exit stage and fare table | TAP-117, TAP-118 | `backend/routers/passenger.py`; `backend/services/journeys.py`; `backend/services/fares.py`; `frontend/src/pages/passenger/ScanPage.tsx` | test_journeys::test_fare_versioning_does_not_change_past_journeys | Implemented | Pass |
| FR-12 | Settle fare, release rest, mark Completed | TAP-117, TAP-118 | `backend/services/journeys.py`; `backend/services/wallet.py`; `frontend/src/pages/passenger/ScanPage.tsx` | test_journeys::test_dynamic_qr_full_journey_holds_max_and_charges_actual | Implemented | Pass |
| FR-13 | Conductor-assisted scan of the passenger wallet QR | TAP-117, TAP-118 | `backend/routers/crew.py`; `backend/services/qr.py`; `frontend/src/pages/conductor/AssistPage.tsx`; `frontend/src/pages/passenger/WalletQrPage.tsx` | test_journeys::test_conductor_assisted_qr_and_replay_protection, test_nic_pass_key_fallback_and_lockout | Implemented | Pass |
| FR-14 | Journey states | TAP-117, TAP-118 | `backend/services/journeys.py`; `backend/models.py`; `frontend/src/pages/passenger/JourneyDetailPage.tsx` | test_journeys::test_same_stage_exit_becomes_exception_and_admin_releases | Implemented, modified | Pass |
| FR-15 | Offline event storage | TAP-127, TAP-5 | — | — | Removed by scope change (TAP-5, see SCOPE_CHANGE.md) | N/A |
| FR-16 | UUIDs for offline events | TAP-127, TAP-5 | — | — | Removed by scope change (TAP-5, see SCOPE_CHANGE.md) | N/A |
| FR-17 | Automatic sync | TAP-127, TAP-5 | — | — | Removed by scope change (TAP-5, see SCOPE_CHANGE.md) | N/A |
| FR-18 | Idempotent sync processing | TAP-127, TAP-5 | — | — | Removed by scope change (TAP-5, see SCOPE_CHANGE.md) | N/A |
| FR-19 | Sync status feedback | TAP-127, TAP-5 | — | — | Removed by scope change (TAP-5, see SCOPE_CHANGE.md) | N/A |
| FR-20 | Bus registration with admin approval | TAP-121, TAP-122 | `backend/routers/owner.py`; `backend/routers/admin.py`; `frontend/src/pages/owner/FleetPage.tsx`; `frontend/src/pages/admin/ApprovalsPage.tsx` | test_auth::test_owner_registration_pending_until_admin_approves | Implemented | Pass |
| FR-21 | Fleet view with status and assignments | TAP-121, TAP-122 | `backend/routers/owner.py`; `frontend/src/pages/owner/FleetPage.tsx` | Manual: Fleet page | Implemented | Pending - system test on stage (Task 26) |
| FR-22 | Crew account creation | TAP-121, TAP-122 | `backend/routers/owner.py`; `backend/services/accounts.py`; `frontend/src/pages/owner/CrewPage.tsx` | test_payments_admin::test_crew_creation_returns_temporary_password_and_forces_change | Implemented | Pass |
| FR-23 | Crew assignment to buses | TAP-121, TAP-122 | `backend/routers/owner.py`; `frontend/src/pages/owner/CrewPage.tsx` | Manual: Crew page assignment | Implemented | Pending - system test on stage (Task 26) |
| FR-24 | Owner transaction reports, filter by date and bus | TAP-121, TAP-122 | `backend/routers/owner.py`; `backend/services/reports.py`; `frontend/src/pages/owner/ReportsPage.tsx` | test_payments_admin::test_owner_reports_use_real_journeys, test_owner_cannot_see_other_owners_bus | Implemented, modified | Pass |
| FR-25 | Weekly/monthly settlement summary | TAP-121, TAP-122 | `backend/routers/owner.py`; `backend/services/reports.py`; `frontend/src/pages/owner/SettlementPage.tsx` | Manual: Settlement page | Implemented, modified | Pending - system test on stage (Task 26) |
| FR-26 | Operator approval | TAP-121, TAP-122 | `backend/routers/admin.py`; `frontend/src/pages/admin/ApprovalsPage.tsx` | test_auth::test_owner_registration_pending_until_admin_approves | Implemented | Pass |
| FR-27 | Route and stage management | TAP-121, TAP-122 | `backend/routers/admin.py`; `frontend/src/pages/admin/RoutesPage.tsx` | test_payments_admin::test_admin_route_stage_management | Implemented | Pass |
| FR-28 | Fare table management with audit | TAP-121, TAP-122 | `backend/routers/admin.py`; `backend/services/fares.py`; `backend/services/audit.py`; `frontend/src/pages/admin/RoutesPage.tsx` | test_journeys::test_fare_versioning_does_not_change_past_journeys | Implemented | Pass |
| FR-29 | View / suspend / reset passwords | TAP-121, TAP-122 | `backend/routers/admin.py`; `backend/routers/auth.py`; `backend/services/accounts.py`; `frontend/src/pages/admin/UsersPage.tsx`; `frontend/src/pages/auth/AuthPage.tsx` | test_auth::test_suspended_user_cannot_act, test_password_reset_with_otp | Implemented | Pass |
| FR-30 | Oversight reports | TAP-121, TAP-122 | `backend/routers/admin.py`; `backend/services/reports.py`; `frontend/src/pages/admin/AdminOverview.tsx`; `frontend/src/pages/admin/TransactionsPage.tsx` | test_payments_admin::test_admin_oversight_settings_and_audit | Implemented, modified | Pass |
| FR-31 | Manual cash ticket | TAP-117, TAP-118, TAP-121 | `backend/routers/crew.py`; `frontend/src/pages/conductor/CashTicketPage.tsx` | test_journeys::test_cash_ticket_idempotent | Implemented | Pass |
| FR-32 | Static / printed QR | TAP-117, TAP-118, TAP-121 | `backend/routers/owner.py`; `backend/services/qr.py`; `frontend/src/pages/owner/FleetPage.tsx` | test_journeys::test_static_qr_requires_passenger_stage | Implemented | Pass |
| FR-33 | Exception workflow with admin review | TAP-117, TAP-118, TAP-121 | `backend/routers/admin.py`; `backend/routers/passenger.py`; `backend/services/journeys.py`; `frontend/src/pages/admin/ExceptionsPage.tsx`; `frontend/src/pages/passenger/JourneyDetailPage.tsx` | test_journeys::test_missed_exit_flagged_after_timeout_then_admin_charges, test_dispute_and_refund | Implemented, modified | Pass |
| FR-34 | Receipt emails via Brevo | TAP-113 | `backend/services/notifications.py`; `backend/services/journeys.py`; `frontend/src/pages/admin/NotificationsPage.tsx` | test_payments_admin::test_email_status_without_brevo_and_on_failure | Implemented (mock-tested only) | Pass |
| FR-35 | Alerts: top-up, low balance, password change | TAP-113 | `backend/services/notifications.py`; `backend/services/payments.py`; `backend/services/wallet.py`; `backend/services/accounts.py`; `frontend/src/pages/admin/NotificationsPage.tsx` | test_payments_admin::test_email_status_without_brevo_and_on_failure | Implemented (mock-tested only) | Pass |

## Non-functional requirements

| NFR | Requirement | Jira | Evidence | Result |
| --- | --- | --- | --- | --- |
| Performance | QR scan validated quickly | TAP-139 | `test_nfr::test_qr_entry_and_exit_validated_quickly`; see `NFR_RESULTS.md` | Pass |
| Performance | Page load under 2 s | TAP-139 | Lighthouse, see `NFR_RESULTS.md` | Pending - system test on stage (Task 26) |
| Performance | 50 concurrent scans | TAP-139 | Load test not run yet, see `NFR_RESULTS.md` section 3 | Pending - system test on stage (Task 26) |
| Security | Role-based access control | TAP-139 | `test_nfr::test_role_based_access_control`, `test_auth::test_rbac` | Pass |
| Security | SQL injection | TAP-139 | `test_nfr::test_sql_injection_in_login_is_rejected`, `test_sql_injection_in_admin_search_returns_no_rows` | Pass |
| Security | Encrypted personal data | TAP-109 | `test_auth::test_pii_is_encrypted_at_rest` | Pass |
| Coding standards | TypeScript strict mode, Prettier, unit tests | TAP-135, TAP-136 | `npm run build`, `npm test` | Pass |
