import { useState } from 'react';
import { Printer } from 'lucide-react';
import { api } from '../../lib/api';
import { dateOnly, dateTime, rs, todayLocal } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import { Alert, Button, Card, Field, Input, Loadable, PageHeader, Stat, Table, Tabs, Td } from '../../components/ui';

export interface SettlementTotals {
  digital_fares: number;
  cash_fares: number;
  refunds: number;
  total_revenue: number;
  digital_journeys: number;
  cash_passengers: number;
  open_journeys: number;
  open_hold_amount: number;
}

export interface Settlement {
  period: 'weekly' | 'monthly';
  date_from: string;
  date_to: string;
  business_name: string;
  totals: SettlementTotals;
  buses: (SettlementTotals & { bus_id: number; plate: string; route: string | null })[];
  generated_at: string;
}

/** FR-25: weekly / monthly settlement summary from recorded journeys and cash tickets. */
export default function SettlementPage() {
  const [period, setPeriod] = useState<'weekly' | 'monthly'>('weekly');
  const [anchor, setAnchor] = useState(todayLocal());
  const state = useApi(() => api.get<Settlement>('/api/v1/owner/reports/settlement', { period, anchor }), [period, anchor]);

  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <PageHeader title="Settlement summary" subtitle="Revenue per bus for the selected week or month." actions={<Button variant="secondary" onClick={() => window.print()}><Printer className="h-4 w-4" /> Print / PDF</Button>} />
      <Card className="print:hidden">
        <Tabs value={period} onChange={setPeriod} options={[{ value: 'weekly', label: 'Weekly' }, { value: 'monthly', label: 'Monthly' }]} />
        <Field label="Any date in the period" className="max-w-xs"><Input type="date" value={anchor} onChange={(e) => setAnchor(e.target.value)} /></Field>
      </Card>
      <Loadable state={state}>{(s) => <SettlementView s={s} />}</Loadable>
    </div>
  );
}

export function SettlementView({ s }: { s: Settlement }) {
  return (
    <>
      <Card title={`${s.business_name} · ${s.period === 'weekly' ? 'Week' : 'Month'} ${dateOnly(s.date_from)} – ${dateOnly(s.date_to)}`} subtitle={`Generated ${dateTime(s.generated_at)}`}>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Total revenue" value={rs(s.totals.total_revenue)} tone="green" />
          <Stat label="Digital fares" value={rs(s.totals.digital_fares)} hint={`${s.totals.digital_journeys} journeys`} />
          <Stat label="Cash fares" value={rs(s.totals.cash_fares)} hint={`${s.totals.cash_passengers} passengers`} />
          <Stat label="Refunds" value={rs(s.totals.refunds)} tone={s.totals.refunds ? 'amber' : undefined} />
        </div>
        {s.totals.open_journeys > 0 && (
          <Alert tone="info" className="mt-3">{s.totals.open_journeys} journey(s) are still open or under review with {rs(s.totals.open_hold_amount)} on hold; they are not counted as revenue until settled.</Alert>
        )}
      </Card>
      <Card title="Per bus">
        <Table head={['Bus', 'Route', 'Digital', 'Cash', 'Refunds', 'Total', 'Journeys', 'Cash pax']} empty={!s.buses.length}>
          {s.buses.map((b) => (
            <tr key={b.bus_id}>
              <Td><b>{b.plate}</b></Td><Td>{b.route ?? '—'}</Td>
              <Td>{rs(b.digital_fares)}</Td><Td>{rs(b.cash_fares)}</Td><Td>{rs(b.refunds)}</Td>
              <Td><b>{rs(b.total_revenue)}</b></Td><Td>{b.digital_journeys}</Td><Td>{b.cash_passengers}</Td>
            </tr>
          ))}
        </Table>
      </Card>
    </>
  );
}
