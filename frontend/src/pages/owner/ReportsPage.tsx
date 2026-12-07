import { useState } from 'react';
import { Download } from 'lucide-react';
import { api, downloadFile, errorText } from '../../lib/api';
import { daysAgoLocal, dateTime, rs, todayLocal } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import { Alert, Button, Card, Field, Input, Loadable, PageHeader, Select, Stat, StatusBadge, Table, Td } from '../../components/ui';
import type { OwnerBus } from './FleetPage';

interface Report {
  date_from: string;
  date_to: string;
  totals: { digital_fares: number; cash_fares: number; total_revenue: number; journeys: number; cash_tickets: number; open_journeys: number; exceptions: number; held_amount: number };
  rows: { type: string; reference: string; occurred_at: string; bus: string; route: string; from: string; to: string | null; passengers: number; amount: number; held: number; status: string }[];
}

/** FR-24: journeys and cash tickets for the fleet, filterable and exportable as CSV. */
export default function ReportsPage() {
  const [from, setFrom] = useState(daysAgoLocal(6));
  const [to, setTo] = useState(todayLocal());
  const [busId, setBusId] = useState('');
  const buses = useApi(() => api.get<{ items: OwnerBus[] }>('/api/v1/owner/buses'));
  const query = { date_from: from, date_to: to, bus_id: busId || null };
  const report = useApi(() => api.get<Report>('/api/v1/owner/reports/transactions', query), [from, to, busId]);
  const [error, setError] = useState<string | null>(null);

  const exportCsv = async () => {
    setError(null);
    try {
      await downloadFile('/api/v1/owner/reports/transactions', { ...query, format: 'csv' }, `tapride-transactions-${from}-to-${to}.csv`);
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <PageHeader title="Transaction reports" subtitle="Digital journeys and cash tickets for your buses." actions={<Button variant="secondary" onClick={exportCsv}><Download className="h-4 w-4" /> Export CSV</Button>} />
      <Card>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="From"><Input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></Field>
          <Field label="To"><Input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} /></Field>
          <Field label="Bus">
            <Select value={busId} onChange={(e) => setBusId(e.target.value)}>
              <option value="">All buses</option>
              {buses.data?.items.map((b) => <option key={b.id} value={b.id}>{b.plate_number}</option>)}
            </Select>
          </Field>
        </div>
      </Card>
      <Alert tone="error">{error}</Alert>
      <Loadable state={report}>
        {(r) => (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Stat label="Total revenue" value={rs(r.totals.total_revenue, false)} tone="green" />
              <Stat label="Digital fares" value={rs(r.totals.digital_fares, false)} hint={`${r.totals.journeys} journeys`} />
              <Stat label="Cash fares" value={rs(r.totals.cash_fares, false)} hint={`${r.totals.cash_tickets} tickets`} />
              <Stat label="Open / exceptions" value={`${r.totals.open_journeys} / ${r.totals.exceptions}`} hint={`${rs(r.totals.held_amount, false)} held`} tone={r.totals.exceptions ? 'amber' : undefined} />
            </div>
            <Card>
              <Table head={['Time', 'Type', 'Bus', 'Route', 'From → To', 'Pax', 'Amount', 'Status']} empty={!r.rows.length}>
                {r.rows.map((row) => (
                  <tr key={row.reference}>
                    <Td className="whitespace-nowrap">{dateTime(row.occurred_at)}</Td>
                    <Td>{row.type}</Td>
                    <Td>{row.bus}</Td>
                    <Td>{row.route}</Td>
                    <Td>{row.from} → {row.to ?? '—'}</Td>
                    <Td>{row.passengers}</Td>
                    <Td>{rs(row.amount, false)}{row.held > 0 && <p className="text-xs text-[#6e7a91]">{rs(row.held, false)} held</p>}</Td>
                    <Td><StatusBadge status={row.status} /></Td>
                  </tr>
                ))}
              </Table>
            </Card>
          </>
        )}
      </Loadable>
    </div>
  );
}
