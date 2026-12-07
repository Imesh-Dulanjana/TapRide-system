import { api } from '../../lib/api';
import { useApi } from '../../lib/hooks';
import type { RouteInfo } from '../../lib/types';

export interface Activity {
  type: string;
  id: string;
  title: string;
  detail: string;
  amount: number | null;
  status: string;
  occurred_at: string;
}

export interface ConductorDashboard {
  assigned: boolean;
  message?: string;
  shift: string | null;
  bus: { id: number; plate_number: string; seat_capacity: number; current_stage_id: number | null } | null;
  route: RouteInfo | null;
  driver: { name: string; shift: string | null } | null;
  conductor: { name: string; shift: string | null } | null;
  summary: {
    date: string;
    digital_fares: number;
    digital_journeys: number;
    cash_fares: number;
    cash_tickets: number;
    passengers: number;
    open_journeys: number;
  } | null;
  recent: Activity[];
}

export function useConductorDashboard() {
  return useApi(() => api.get<ConductorDashboard>('/api/v1/conductor/dashboard'));
}

export async function setCurrentStage(stageId: number): Promise<{ current_stage_id: number; name: string }> {
  return api.put('/api/v1/conductor/current-stage', { stage_id: stageId });
}

export function activeStages(route: RouteInfo | null) {
  return (route?.stages ?? []).filter((s) => s.is_active).sort((a, b) => a.stage_order - b.stage_order);
}
