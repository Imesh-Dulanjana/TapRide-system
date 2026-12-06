import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Printer } from 'lucide-react';
import { api, errorText } from '../../lib/api';
import { dateTime, METHOD_LABEL, rs } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import type { JourneyPayload, ReceiptInfo } from '../../lib/types';
import { Alert, Button, Card, Field, Loadable, StatusBadge, Textarea } from '../../components/ui';

export default function JourneyDetailPage() {
  const { id } = useParams();
  const state = useApi(async () => {
    const j = await api.get<JourneyPayload>(`/api/v1/passenger/journeys/${id}`);
    if (j.receipt_number) return api.get<JourneyPayload & { receipt: ReceiptInfo }>(`/api/v1/passenger/journeys/${id}/receipt`);
    return { ...j, receipt: null as ReceiptInfo | null };
  }, [id]);

  return (
    <div className="mx-auto max-w-xl space-y-4">
      <Link to="/passenger/history" className="text-sm font-bold text-[#2156e8] print:hidden">← History</Link>
      <Loadable state={state}>
        {(j) => (
          <>
            <Card>
              <div className="mb-4 flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-bold uppercase tracking-wide text-[#6e7a91]">{j.receipt ? 'Digital receipt' : 'Journey'}</p>
                  <h1 className="font-['Manrope',sans-serif] text-xl font-extrabold">{j.receipt?.receipt_number ?? `Journey #${j.id}`}</h1>
                </div>
                <StatusBadge status={j.status} />
              </div>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
                <Item k="Route" v={`${j.route.route_code} · ${j.route.name}`} />
                <Item k="Bus" v={j.bus?.plate_number} />
                <Item k="From" v={j.entry_stage.name} />
                <Item k="To" v={j.exit_stage?.name} />
                <Item k="Boarded" v={dateTime(j.entry_time)} />
                <Item k="Exited" v={dateTime(j.exit_time)} />
                <Item k="Entry by" v={METHOD_LABEL[j.entry_method] ?? j.entry_method} />
                <Item k="Exit by" v={j.exit_method ? METHOD_LABEL[j.exit_method] ?? j.exit_method : '—'} />
                <Item k="Maximum fare held" v={rs(j.hold_amount)} />
                <Item k="Fare charged" v={rs(j.fare_amount)} strong />
                {j.receipt && <Item k="Hold released" v={rs(j.receipt.released_amount)} />}
                {j.receipt && <Item k="Balance after" v={rs(j.receipt.balance_after)} />}
              </dl>
              {j.exception_reason && <Alert tone="warning" className="mt-4">{j.exception_reason}</Alert>}
              {j.receipt && (
                <Button variant="secondary" className="mt-4 print:hidden" onClick={() => window.print()}>
                  <Printer className="h-4 w-4" /> Print / save as PDF
                </Button>
              )}
            </Card>
            {j.status === 'completed' && (j.fare_amount ?? 0) > 0 && <DisputeForm journeyId={j.id} />}
          </>
        )}
      </Loadable>
    </div>
  );
}

function Item({ k, v, strong }: { k: string; v: string | null | undefined; strong?: boolean }) {
  return (
    <div>
      <dt className="text-xs text-[#6e7a91]">{k}</dt>
      <dd className={strong ? 'text-base font-extrabold' : 'font-semibold'}>{v || '—'}</dd>
    </div>
  );
}

function DisputeForm({ journeyId }: { journeyId: number }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ message: string }>(`/api/v1/passenger/journeys/${journeyId}/dispute`, { description: text });
      setDone(r.message);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title="Report a problem with this fare" subtitle="An administrator reviews disputes and can refund an overcharge to your wallet." className="print:hidden">
      {done ? <Alert tone="success">{done}</Alert> : (
        <div className="space-y-3">
          <Alert tone="error">{error}</Alert>
          <Field label="What went wrong?" hint="10–1000 characters, e.g. the stage where you actually got off.">
            <Textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} />
          </Field>
          <Button variant="secondary" busy={busy} disabled={text.trim().length < 10} onClick={submit}>Submit dispute</Button>
        </div>
      )}
    </Card>
  );
}
