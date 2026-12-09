# System test – Conductor and driver flows (TAP-130)

| | |
| --- | --- |
| Tester | Dinara Thareen (run with Claude Code in its built-in browser) |
| Date | 7 Dec 2026 |
| Stage commit (`git log --oneline -1`) | `af426a6 Merge pull request #97 from manukailangasinghe1-spec/main` |
| Environment | macOS 26.5.1, Claude Code built-in browser (no camera access), backend `uvicorn` on :8001 (port 8000 was in use), frontend production build (`npm run preview`) on :4173, PostgreSQL 17.12. No phone used |
| Test data | Fresh database seeded with `python manage.py seed --password <your password>`. Conductor 1 = 0722000010 (bus NB-4521), Driver 1 = 0722000011, passengers 0760000001–0760000010 have Rs. 1,000 |

Fill in **Actual result** with what really happened and **Result** with Pass / Fail / Not tested (give the reason).
Screenshots go in `docs/testing/screenshots/conductor-driver/` named by test ID. Do not show passwords, pass keys or OTP codes.
Tip: use two browser windows (normal + incognito): one signed in as the conductor, one as the passenger.

| ID | Test case | Steps | Test data | Expected result | Actual result | Result |
| --- | --- | --- | --- | --- | --- | --- |
| ST-C-01 | Conductor login and dashboard | Sign in as Conductor 1, open `/conductor/dashboard` | 0722000010 | Dashboard shows bus NB-4521, route and today's activity | Signed in and `/conductor/dashboard` opened the dashboard: bus NB-4521, route NCP-01 Anuradhapura - Polonnaruwa, shift, driver, today's totals (all 0) and an empty activity list. | Pass |
| ST-C-02 | Set current stage | On the dashboard, change the current stage | Stage 1 | Stage saved and shown on the bus QR page | The bus started at stage 1, so changed it to 2 (Mihintale Junction) on the dashboard, and the bus QR page showed stage 2. Then set it back to 1 and the QR page showed Anuradhapura New Bus Stand. | Pass |
| ST-C-03 | Rolling bus QR | Open `/conductor/bus-qr`, wait about 60 s | – | QR shown with Entry/Exit; it refreshes about every minute | QR shown with Entry and Exit tabs. The code changed by itself after 53 s and again after 56 s. | Pass |
| ST-C-04 | Passenger entry | Passenger scans the Entry QR (camera or the code field on `/passenger/scan`) | Passenger 0760000001 | Journey opens; maximum fare is held; available balance goes down by the held amount | Entered the Entry code in the code field (camera not used). "Journey started" at stage 1. Rs. 295 held; available went from Rs. 1,000 to Rs. 705. | Pass |
| ST-C-05 | Passenger exit and fare | Conductor sets a later stage; passenger scans the Exit QR | Stage 3 | Actual fare charged, rest released, receipt created; held balance back to 0 | Exit at stage 3 (Thirappane): Rs. 90 charged, Rs. 205 released, balance Rs. 910, nothing on hold. Receipt TR-20261207-000001 created. | Pass |
| ST-C-06 | Entry with low balance | Passenger with Rs. 0 scans Entry | Passenger 0760000011 (no balance) | Entry refused with a clear message; no journey created | Refused: "Insufficient balance. Rs. 295 is required for the maximum-fare hold; available balance is Rs. 0.00. Please top up." Journey history stayed empty. | Pass |
| ST-C-07 | Reused / old QR | Scan the same Exit/Entry code again after it changes, or edit one character of the code | – | QR rejected (expired / invalid / already used) | Expired Entry code: "This QR code has expired. Scan the latest code." One character changed: "This QR code could not be verified." Same Exit code used again before it expired: "No active journey found." Nothing was charged. | Pass |
| ST-C-08 | Assisted entry with wallet QR | `/conductor/assist` → scan or paste the passenger's wallet QR (`/passenger/wallet-qr`) | Passenger 0760000002 | Journey opens for that passenger; the same wallet QR cannot be used twice | Entered the wallet QR code in the code field (camera not used). Entry recorded for Test Passenger 2 at stage 3, Rs. 295 held. Same code again before it expired: "This passenger QR code was already used." | Pass |
| ST-C-09 | Assisted exit with NIC + pass key, and lockout | Assist exit with NIC and pass key; then enter a wrong pass key several times | Passenger's NIC and pass key | Correct key closes the journey; repeated wrong keys lock it with a message | Correct NIC and pass key closed the journey (stage 3 to 5, Rs. 120, balance Rs. 880). **Each wrong pass key signed the conductor out to the login page with no error message** (5 out of 5 times). After signing in again each time, the lock did work: after 5 wrong keys even the correct key gave "Too many failed attempts. Pass key is locked for 15 minutes." See bug 1. | Fail |
| ST-C-10 | Cash ticket (no double entry) | `/conductor/cash` → record a cash ticket, submit the same form twice quickly | Stages 1 → 2 | Ticket saved once only; listed in today's activity | Stages 1 to 2, Rs. 60, double-clicked Record ticket. One request was sent and one ticket (#1) saved. Dashboard shows 1 ticket, Rs. 60, listed once in recent activity. | Pass |
| ST-C-11 | Camera scan on a real phone | Open the app on a phone (needs HTTPS, e.g. a tunnel) and scan the bus QR shown on the PC | Phone model / browser | Camera opens and the scan is accepted. If HTTPS is not possible, mark **Not tested** and write why | Not run: the test build was only on localhost, with no HTTPS address for a phone to open. | Not tested |
| ST-C-12 | Driver dashboard | Sign in as Driver 1 | 0722000011 | Shows today's bus, route, stages and assignment; no conductor or wallet actions | Shows bus NB-4521, route NCP-01, all 8 stages with the current one highlighted, shift, conductor and assignment. Menu has only Dashboard and Account. Conductor and wallet API calls with the driver's login returned 403. | Pass |
| ST-C-13 | Role protection | As conductor, open `/owner/fleet` and `/admin` | – | Access refused | Both pages sent the conductor back to the conductor dashboard; no owner or admin data shown. Owner and admin API calls with the conductor's login returned 403. | Pass |

## Summary

| Total | Pass | Fail | Not tested |
| --- | --- | --- | --- |
| 13 | 11 | 1 | 1 |

Bugs found (Jira key and one line each):

1. (Jira key to be added) ST-C-09: a wrong passenger pass key on `/conductor/assist` signs the conductor out. `POST /api/v1/conductor/assist/pass-key` returns 401 for a wrong key (`backend/routers/crew.py`), and the frontend signs the user out on every 401 (`frontend/src/lib/api.ts`, `frontend/src/lib/auth.tsx`).

Also noticed (does not change a result):

- On `/conductor/assist`, the previous passenger's NIC stays in the form after "Next passenger".
