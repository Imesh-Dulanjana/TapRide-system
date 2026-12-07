# TAP-84 — Bus Owner Dashboard (frontend)

## What was built
- `frontend/src/pages/OwnerDashboard.tsx` — owner dashboard at `/owner/dashboard`, matching the TAP-84 Figma design (header, operations banner, 4 overview stat cards, revenue card with CSS-only bar chart, active buses list, quick actions).
- `frontend/src/pages/OwnerModulePlaceholder.tsx` — shared Sprint 3 placeholder for Fleet, Crew, Reports, Maintenance, Schedules, Alerts (`/owner/<module>`).
- `/operator` redirects to `/owner/dashboard` (route only; `AuthPortal.tsx` untouched).

## Architecture
```
features/owner-dashboard/
  types.ts                 # all data interfaces (no `any`)
  services/dashboardService.ts  # calls the /api/v1/owner/dashboard/* endpoints
  hooks/useDashboardData.ts     # loading state, 60s auto-refresh (paused when tab hidden), manual refresh
  components/              # StatCard, RevenueCard, ActiveBusesSection, QuickActions, DashboardStates
```
UI components only receive typed props; all fetching/formatting decisions live in the hook/service.

## Data source
- The dashboard always calls the real backend (`VITE_API_BASE_URL`); the mock data and `VITE_USE_MOCK` switch were removed.
- Backend contract (three endpoints under `/api/v1/owner/dashboard/`): see
  [TAP-84-owner-dashboard-api-contract.md](TAP-84-owner-dashboard-api-contract.md).
- "TapRide Operations: ACTIVE" means the owner is approved and has at least one active bus.

## States
- Loading skeleton while the first request runs.
- Error state with retry; the refresh button and auto-refresh keep working, and cached data survives a failed refresh.
- Empty state per section when the owner has no buses or journeys yet.

## Accessibility
Semantic landmarks/headings, `aria-live` refresh announcements, `role="img"` + screen-reader summary for the bar chart, visible focus states (existing global `:focus-visible` rule).
