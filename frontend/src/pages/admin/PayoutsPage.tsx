import { useState } from 'react';
import { Download } from 'lucide-react';
import { api, errorText } from '../../lib/api';
import { dateTime, rs, todayLocal } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import { Alert, Button, Card, Field, Input, Loadable, PageHeader, Select, Stat, StatusBadge, Table, Tabs, Td } from '../../components/ui';
import { SettlementView, type Settlement } from '../owner/SettlementPage';

interface OwnerRow { id: number; business_name: string; status: string }
interface Payout {
  id: number; batch_ref: string; owner_id: number; period_month: string; gross_amount: number; commission_amount: number;
  tax_amount: number; net_payout: number; bank_account: string; status: string; gateway_reference: string | null; created_at: string | null;
}
interface TaxReport {
  period_month: string; settlement_count: number; total_gross: number; total_commission: number; total_tax: number;
  total_net_payout: number; tax_rate: number; commission_rate: number; csv_export: string; settlements: Payout[];
}

const thisMonth = () => todayLocal().slice(0, 7);

/**
 * Operator settlement review (FR-25 data) and the TAP-98 payout batch record.
 * Recording a payout does not move money: the batch stays PROCESSING until the
 * payout provider's webhook reports COMPLETED or FAILED.
 */
export default function PayoutsPage() {
  const owners = useApi(() => api.get<{ items: OwnerRow[] }>('/api/v1/admin/owners', { status: 'approved' }));
  const [ownerId, setOwnerId] = useState<number | ''>('');
  const [period, setPeriod] = useState<'weekly' | 'monthly'>('monthly');
  const [anchor, setAnchor] = useState(todayLocal());
  const owner = ownerId || owners.data?.items[0]?.id || null;
  const summary = useApi(() => (owner ? api.get<Settlement>(`/api/v1/admin/owners/${owner}/settlement`, { period, anchor }) : Promise.resolve(null as unknown as Settlement)), [owner, period, anchor]);

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader title="Operator settlements & payouts" subtitle="Review revenue per operator, record payout batches and export the monthly tax report." />
      <Card>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Operator">
            <Select value={owner ?? ''} onChange={(e) => setOwnerId(e.target.value ? Number(e.target.value) : '')}>
              {owners.data?.items.map((o) => <option key={o.id} value={o.id}>{o.business_name}</option>)}
            </Select>
          </Field>
          <Field label="Period"><Tabs value={period} onChange={setPeriod} options={[{ value: 'weekly', label: 'Weekly' }, { value: 'monthly', label: 'Monthly' }]} /></Field>
          <Field label="Any date in the period"><Input type="date" value={anchor} onChange={(e) => setAnchor(e.target.value)} /></Field>
        </div>
      </Card>
      {owner ? <Loadable state={summary}>{(s) => (s ? <SettlementView s={s} /> : null)}</Loadable> : <Alert tone="info">No approved operators yet.</Alert>}
      {owner && <DisburseForm ownerId={owner} suggested={period === 'monthly' ? summary.data?.totals.total_revenue : undefined} />}
      <TaxReportCard />
    </div>
  );
}

function DisburseForm({ ownerId, suggested }: { ownerId: number; suggested?: number }) {
  const [month, setMonth] = useState(thisMonth());
  const [gross, setGross] = useState('');
  const [account, setAccount] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Payout | null>(null);

  const submit = async () => {
    if (!window.confirm(`Record a payout batch of ${rs(Number(gross))} gross for ${month}?`)) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await api.post<Payout>('/api/v1/admin/settlements/disburse', { owner_id: ownerId, gross_amount: Number(gross), bank_account: account.trim(), period_month: month }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Record payout batch" subtitle="Calculates the 5% platform commission and 2% levy (TAP-98 rates). The batch stays PROCESSING until the payout provider confirms it.">
      <div className="grid gap-3 sm:grid-cols-4 sm:items-end">
        <Field label="Month"><Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} /></Field>
        <Field label="Gross amount (Rs.)" hint={suggested !== undefined ? `Selected month revenue: ${rs(suggested)}` : undefined}>
          <Input inputMode="decimal" value={gross} onChange={(e) => setGross(e.target.value.replace(/[^\d.]/g, ''))} />
        </Field>
        <Field label="Bank account"><Input value={account} onChange={(e) => setAccount(e.target.value)} autoComplete="off" /></Field>
        <Button busy={busy} disabled={!(Number(gross) > 0) || account.trim().length < 4} onClick={submit}>Record batch</Button>
      </div>
      <Alert tone="error" className="mt-3">{error}</Alert>
      {result && (
        <Alert tone="success" className="mt-3">
          Batch <b>{result.batch_ref}</b> recorded: gross {rs(result.gross_amount)}, commission {rs(result.commission_amount)}, levy {rs(result.tax_amount)}, net {rs(result.net_payout)} — status {result.status}.
        </Alert>
      )}
    </Card>
  );
}

function TaxReportCard() {
  const [month, setMonth] = useState(thisMonth());
  const state = useApi(() => api.get<TaxReport>('/api/v1/admin/settlements/tax-report', { period_month: month }), [month]);
  const download = (r: TaxReport) => {
    const url = URL.createObjectURL(new Blob([r.csv_export], { type: 'text/csv' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `tapride-tax-report-${r.period_month}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <Card title="Monthly tax report" actions={<Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} className="w-44" />}>
      <Loadable state={state}>
        {(r) => (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Stat label="Batches" value={r.settlement_count} />
              <Stat label="Gross" value={rs(r.total_gross)} />
              <Stat label="Commission + levy" value={rs(r.total_commission + r.total_tax)} />
              <Stat label="Net paid out" value={rs(r.total_net_payout)} tone="green" />
            </div>
            <div className="mt-3">
              <Table head={['Batch', 'Operator', 'Gross', 'Net', 'Status', 'Created']} empty={!r.settlements.length}>
                {r.settlements.map((p) => (
                  <tr key={p.id}><Td className="font-mono text-xs">{p.batch_ref}</Td><Td>#{p.owner_id}</Td><Td>{rs(p.gross_amount)}</Td><Td>{rs(p.net_payout)}</Td><Td><StatusBadge status={p.status} /></Td><Td>{dateTime(p.created_at)}</Td></tr>
                ))}
              </Table>
            </div>
            <Button variant="secondary" className="mt-3" disabled={!r.settlement_count} onClick={() => download(r)}><Download className="h-4 w-4" /> Download CSV</Button>
          </>
        )}
      </Loadable>
    </Card>
  );
}
