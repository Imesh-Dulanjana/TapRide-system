import { api } from '../../../lib/api';
import type { ActiveBusesResponse, DashboardData, DashboardSummary, RevenueSummary } from '../types';

// Contract: docs/TAP-84-owner-dashboard-api-contract.md. The owner is resolved from the JWT.
export async function getDashboard(): Promise<DashboardData> {
  const [summary, revenue, activeBuses] = await Promise.all([
    api.get<DashboardSummary>('/api/v1/owner/dashboard/summary'),
    api.get<RevenueSummary>('/api/v1/owner/dashboard/revenue'),
    api.get<ActiveBusesResponse>('/api/v1/owner/dashboard/active-buses'),
  ]);
  return {
    operator: summary.operator,
    operationsOnline: summary.operationsOnline,
    approvalStatus: summary.approvalStatus,
    stats: summary.stats,
    revenue,
    buses: activeBuses.buses,
    generatedAt: summary.generatedAt,
  };
}
