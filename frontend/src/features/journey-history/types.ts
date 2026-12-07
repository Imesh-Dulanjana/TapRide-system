export type TransactionKind =
  | 'top-up'
  | 'journey-fare'
  | 'fare-hold'
  | 'hold-released'
  | 'refund'
  | 'adjustment';

export type TransactionStatus = 'COMPLETED' | 'REFUNDED' | 'ON HOLD' | 'IN PROGRESS' | 'EXCEPTION';

export type MoneyDirection = 'credit' | 'debit';

export interface Transaction {
  id: string;
  kind: TransactionKind;
  title: string;
  subtitle: string;
  dateTime: string;
  amount: number | null;
  direction: MoneyDirection;
  status: TransactionStatus;
  hasReceipt?: boolean;
  journeyId: number | null;
}

export interface Journey {
  id: string;
  routeNumber: string;
  from: string;
  to: string;
  dateTime: string;
  fare: number | null;
  status: TransactionStatus;
  hasReceipt: boolean;
  journeyId: number;
}

export interface WalletSummary {
  currentBalance: number;
  heldBalance: number;
  availableBalance: number;
  totalTopUps: number;
  totalJourneyFares: number;
  updatedAt: string;
}

export interface PageResult<T> {
  items: T[];
  page: number;
  pageSize: number;
  hasMore: boolean;
  nextPage: number | null;
}

export type LoadStatus = 'loading' | 'success' | 'error';

export type HistoryTab = 'transactions' | 'journeys';
