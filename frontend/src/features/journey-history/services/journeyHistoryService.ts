import { api } from '../../../lib/api';
import { formatDateTime } from '../format';
import type { Journey, PageResult, Transaction, WalletSummary } from '../types';

// Wire shapes follow docs/TAP-96-journey-history-api-contract.md. The passenger is
// always resolved from the JWT on the server, never from the URL.

export const PAGE_SIZE = 5;

interface WireWalletSummary {
  current_balance: number;
  held_balance: number;
  available_balance: number;
  total_top_ups: number;
  total_journey_fares: number;
  updated_at: string;
}

interface WireTransaction {
  id: string;
  kind: Transaction['kind'];
  title: string;
  subtitle: string;
  occurred_at: string;
  amount: number | null;
  direction: Transaction['direction'];
  status: Transaction['status'];
  has_receipt?: boolean;
  journey_id?: number | null;
}

interface WireJourney {
  id: string;
  journey_id: number;
  route_number: string;
  from: string;
  to: string;
  occurred_at: string;
  fare: number | null;
  status: Journey['status'];
  has_receipt: boolean;
}

interface WirePage<T> {
  items: T[];
  page: number;
  page_size: number;
  has_more: boolean;
  next_page: number | null;
}

function toPage<W, T>(wire: WirePage<W>, map: (w: W) => T): PageResult<T> {
  return {
    items: wire.items.map(map),
    page: wire.page,
    pageSize: wire.page_size,
    hasMore: wire.has_more,
    nextPage: wire.next_page,
  };
}

export async function getWalletSummary(): Promise<WalletSummary> {
  const wire = await api.get<WireWalletSummary>('/api/v1/passenger/wallet/summary');
  return {
    currentBalance: wire.current_balance,
    heldBalance: wire.held_balance,
    availableBalance: wire.available_balance,
    totalTopUps: wire.total_top_ups,
    totalJourneyFares: wire.total_journey_fares,
    updatedAt: wire.updated_at,
  };
}

/** Inclusive date filter (YYYY-MM-DD, Asia/Colombo business days); empty = no limit. */
export interface DateRange {
  from: string;
  to: string;
}

export async function getTransactions(page: number, range?: DateRange): Promise<PageResult<Transaction>> {
  const wire = await api.get<WirePage<WireTransaction>>('/api/v1/passenger/transactions', {
    page,
    page_size: PAGE_SIZE,
    date_from: range?.from,
    date_to: range?.to,
  });
  return toPage(wire, (w) => ({
    id: w.id,
    kind: w.kind,
    title: w.title,
    subtitle: w.subtitle,
    dateTime: formatDateTime(w.occurred_at),
    amount: w.amount,
    direction: w.direction,
    status: w.status,
    hasReceipt: w.has_receipt ?? false,
    journeyId: w.journey_id ?? null,
  }));
}

export async function getJourneys(page: number): Promise<PageResult<Journey>> {
  const wire = await api.get<WirePage<WireJourney>>('/api/v1/passenger/journeys', { page, page_size: PAGE_SIZE });
  return toPage(wire, (w) => ({
    id: w.id,
    journeyId: w.journey_id,
    routeNumber: w.route_number,
    from: w.from,
    to: w.to,
    dateTime: formatDateTime(w.occurred_at),
    fare: w.fare,
    status: w.status,
    hasReceipt: w.has_receipt,
  }));
}
