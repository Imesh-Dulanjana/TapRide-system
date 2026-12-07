# Non-functional test results (TAP-139)

SRS references: 4.1.1 (performance) and 4.1.5 (security).

## 1. Automated checks

Run from `backend/`:

```bash
python -m pytest tests/test_nfr.py -q -s
```

| Check | Target | Measured | Result |
| --- | --- | --- | --- |
| QR entry scan validation (server) | under 2 s | 114–117 ms | Pass |
| QR exit scan validation and fare charge (server) | under 2 s | 195–218 ms | Pass |
| SQL injection in the login form (`' OR '1'='1`, `'; DROP TABLE users; --`) | rejected, no error, data unchanged | 401 for all 3 attempts, users table intact | Pass |
| SQL injection in admin user search | returns no rows | 0 rows | Pass |
| Admin pages without a token | 401 | 401 | Pass |
| Admin pages with passenger, conductor, driver or owner token | 403 | 403 | Pass |
| Passenger token on conductor and owner endpoints | 403 | 403 | Pass |
| Tampered JWT | 401 | 401 | Pass |

Measured on a Windows 11 laptop with PostgreSQL 16 on the same machine, 7 Dec 2026. The timings are the range over 3 runs of the command above (5 passed each time).

## 2. Manual checks (fill in on the stage build)

Run the production build: `cd frontend && npm run build && npm run preview`, then open Chrome DevTools → Lighthouse → Mobile → Performance.

| Page | Target | First Contentful Paint | Largest Contentful Paint | Lighthouse score | Result |
| --- | --- | --- | --- | --- | --- |
| Landing `/` | page load under 2 s | | | | |
| Login `/login` | page load under 2 s | | | | |
| Passenger home `/passenger` | page load under 2 s | | | | |
| Routes & fares `/routes` | page load under 2 s | | | | |

| Check | How | Expected | Actual | Result |
| --- | --- | --- | --- | --- |
| Scan time on a phone | Time from pointing the camera at the Entry QR to the "boarded" message | under 3 s | | |
| Offline behaviour | Turn off Wi-Fi, try a top-up | "You are offline … nothing was saved" | | |
| HTTPS | Open the deployed site | padlock shown, no mixed content | | |

Add screenshots of the Lighthouse reports to `docs/testing/screenshots/`.

## 3. Not tested

- Load test with 50 concurrent scans (no load-testing tool in the project).
- Real Stripe and Brevo calls in production mode (test mode only).
