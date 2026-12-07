import { useCallback, useState } from 'react';
import { Button, Input, PageHeader } from '../components/ui';
import BalanceCard from '../components/journey-history/BalanceCard';
import HistoryTabs from '../components/journey-history/HistoryTabs';
import JourneyCard from '../components/journey-history/JourneyCard';
import LoadMoreButton from '../components/journey-history/LoadMoreButton';
import TransactionCard from '../components/journey-history/TransactionCard';
import {
  BalanceCardSkeleton,
  EmptyState,
  ErrorState,
  ListSkeleton,
  LoadMoreError,
} from '../components/journey-history/HistoryStates';
import { todayLocal } from '../lib/format';
import { useHistoryList } from '../features/journey-history/hooks/useHistoryList';
import { useWalletSummary } from '../features/journey-history/hooks/useWalletSummary';
import { getJourneys, getTransactions, type DateRange } from '../features/journey-history/services/journeyHistoryService';
import type { HistoryTab } from '../features/journey-history/types';

const LIST_TITLE: Record<HistoryTab, string> = {
  transactions: 'Recent Transactions',
  journeys: 'Recent Journeys',
};

export default function JourneyHistoryPage() {
  const [activeTab, setActiveTab] = useState<HistoryTab>('transactions');
  const wallet = useWalletSummary();
  const [range, setRange] = useState<DateRange>({ from: '', to: '' });
  const fetchTransactions = useCallback((page: number) => getTransactions(page, range), [range]);
  const transactions = useHistoryList(fetchTransactions);
  const filtered = Boolean(range.from || range.to);
  const journeys = useHistoryList(getJourneys);
  const isTransactionsTab = activeTab === 'transactions';

  return (
    <div className="text-[#0F1B2D]">
      <PageHeader title="History" subtitle="Wallet transactions and journeys" />
      <div className="w-full max-w-[1100px]">

        {wallet.status === 'loading' && (
          <BalanceCardSkeleton label="Loading wallet balance…" />
        )}
        {wallet.status === 'error' && (
          <ErrorState
            title="Couldn't load your wallet balance"
            message={wallet.error ?? 'Please try again.'}
            onRetry={wallet.reload}
          />
        )}
        {wallet.status === 'success' && wallet.summary && (
          <BalanceCard summary={wallet.summary} />
        )}

        <div className="mt-3.5 md:mt-5">
          <HistoryTabs activeTab={activeTab} onChange={setActiveTab} />
        </div>

        <section
          id="history-panel"
          role="tabpanel"
          aria-labelledby={`history-tab-${activeTab}`}
          aria-busy={
            isTransactionsTab
              ? transactions.status === 'loading'
              : journeys.status === 'loading'
          }
          className="mt-5"
        >
          <div className="mb-2.5 flex items-end justify-between gap-3">
            <h2 className="font-['Manrope',sans-serif] text-[13px] font-extrabold md:text-[15px]">
              {LIST_TITLE[activeTab]}
            </h2>
            <span className="text-[9px] font-medium text-slate-400 md:text-[10px]">
              Latest activity
            </span>
          </div>

          {isTransactionsTab ? (
            <>
              {/* FR-6: date filter for the transaction history */}
              <div className="mb-3 flex flex-wrap items-end gap-2">
                <label className="text-xs font-bold text-[#3c4860]">
                  From
                  <Input type="date" value={range.from} max={range.to || todayLocal()}
                    onChange={(e) => setRange((r) => ({ ...r, from: e.target.value }))} className="mt-1 w-40" />
                </label>
                <label className="text-xs font-bold text-[#3c4860]">
                  To
                  <Input type="date" value={range.to} min={range.from || undefined} max={todayLocal()}
                    onChange={(e) => setRange((r) => ({ ...r, to: e.target.value }))} className="mt-1 w-40" />
                </label>
                {filtered && (
                  <Button variant="ghost" size="sm" onClick={() => setRange({ from: '', to: '' })}>Clear dates</Button>
                )}
              </div>
              {transactions.status === 'loading' && (
                <ListSkeleton label="Loading transactions…" />
              )}
              {transactions.status === 'error' && (
                <ErrorState
                  title="Couldn't load transactions"
                  message={transactions.error ?? 'Please try again.'}
                  onRetry={transactions.reload}
                />
              )}
              {transactions.status === 'success' && transactions.items.length === 0 && (
                <EmptyState
                  title={filtered ? 'No transactions in these dates' : 'No transactions yet'}
                  description={filtered ? 'Try a wider date range.' : 'Your top-ups, fares, refunds and holds will appear here.'}
                />
              )}
              {transactions.status === 'success' && transactions.items.length > 0 && (
                <>
                  <div className="grid grid-cols-1 gap-2.5 lg:grid-cols-2 lg:gap-4">
                    {transactions.items.map((transaction) => (
                      <TransactionCard key={transaction.id} transaction={transaction} />
                    ))}
                  </div>
                  {transactions.loadMoreError && (
                    <LoadMoreError
                      message={transactions.loadMoreError}
                      onRetry={transactions.loadMore}
                    />
                  )}
                  {transactions.hasMore && (
                    <LoadMoreButton
                      label="Load More Transactions"
                      loadingLabel="Loading transactions…"
                      isLoading={transactions.isLoadingMore}
                      onClick={transactions.loadMore}
                    />
                  )}
                </>
              )}
            </>
          ) : (
            <>
              {journeys.status === 'loading' && <ListSkeleton label="Loading journeys…" />}
              {journeys.status === 'error' && (
                <ErrorState
                  title="Couldn't load journeys"
                  message={journeys.error ?? 'Please try again.'}
                  onRetry={journeys.reload}
                />
              )}
              {journeys.status === 'success' && journeys.items.length === 0 && (
                <EmptyState
                  title="No journeys yet"
                  description="Trips you take with TapRide will appear here."
                />
              )}
              {journeys.status === 'success' && journeys.items.length > 0 && (
                <>
                  <div className="grid grid-cols-1 gap-2.5 lg:grid-cols-2 lg:gap-4">
                    {journeys.items.map((journey) => (
                      <JourneyCard key={journey.id} journey={journey} />
                    ))}
                  </div>
                  {journeys.loadMoreError && (
                    <LoadMoreError
                      message={journeys.loadMoreError}
                      onRetry={journeys.loadMore}
                    />
                  )}
                  {journeys.hasMore && (
                    <LoadMoreButton
                      label="Load More Journeys"
                      loadingLabel="Loading journeys…"
                      isLoading={journeys.isLoadingMore}
                      onClick={journeys.loadMore}
                    />
                  )}
                </>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
