import { useEffect, useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { api, errorText } from '../../lib/api';
import { dateTime, rs } from '../../lib/format';
import { Alert, Button, Card, Field, Input, Loadable, PageHeader, Select } from '../../components/ui';
import { activeStages, useConductorDashboard } from './useConductor';

interface Ticket {
  id: number;
  client_reference: string;
  from_stage: string;
  to_stage: string;
  fare_amount: number;
  passenger_count: number;
  total: number;
  table_fare_amount: number | null;
  issued_at: string;
  duplicate: boolean;
}

/**
 * FR-31 / UC-06 manual cash ticket. Recorded online only; the client reference makes a
 * retried submission (e.g. after a timeout) safe — it never creates a second ticket.
 */
export default function CashTicketPage() {
  const dash = useConductorDashboard();
  const [from, setFrom] = useState<number | ''>('');
  const [to, setTo] = useState<number | ''>('');
  const [count, setCount] = useState('1');
  const [fare, setFare] = useState('');
  const [tableFare, setTableFare] = useState<number | null>(null);
  const [note, setNote] = useState('');
  const [reference, setReference] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ticket, setTicket] = useState<Ticket | null>(null);

  const currentStage = dash.data?.bus?.current_stage_id ?? null;
  const fromStage = from === '' ? currentStage : from;

  useEffect(() => {
    if (!fromStage || !to || fromStage === to) return;
    let active = true;
    api.get<{ fare: number | null }>('/api/v1/conductor/fare', { from_stage_id: fromStage, to_stage_id: to })
      .then((r) => {
        if (!active) return;
        setTableFare(r.fare);
        if (r.fare !== null) setFare(String(r.fare));
      })
      .catch(() => active && setTableFare(null));
    return () => {
      active = false;
    };
  }, [fromStage, to]);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const t = await api.post<Ticket>('/api/v1/conductor/cash-tickets', {
        client_reference: reference,
        from_stage_id: fromStage,
        to_stage_id: to,
        fare_amount: Number(fare),
        passenger_count: Number(count),
        note: note.trim() || null,
      });
      setTicket(t);
    } catch (err) {
      // Keep the same reference so retrying cannot record the ticket twice.
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const next = () => {
    setTicket(null);
    setTo('');
    setFrom('');
    setCount('1');
    setFare('');
    setNote('');
    setTableFare(null);
    setReference(crypto.randomUUID());
    dash.reload();
  };

  const fareValue = Number(fare);
  const valid = fromStage && to && fromStage !== to && Number.isInteger(fareValue) && fareValue > 0 && Number(count) >= 1;

  return (
    <div className="mx-auto max-w-xl">
      <PageHeader title="Manual cash ticket" subtitle="For passengers paying in cash. Requires a connection; the ticket is saved only when the server confirms it." />
      <Loadable state={dash}>
        {(d) => !d.assigned || !d.route ? <Alert tone="warning">You are not assigned to a bus today.</Alert> : ticket ? (
          <Card>
            <div className="text-center">
              <CheckCircle2 className="mx-auto h-12 w-12 text-[#13955a]" />
              <h2 className="mt-2 text-xl font-extrabold">Cash ticket #{ticket.id} recorded</h2>
              <p className="text-sm text-[#6e7a91]">{ticket.from_stage} → {ticket.to_stage} · {ticket.passenger_count} passenger(s) · {dateTime(ticket.issued_at)}</p>
              <p className="mt-2 text-2xl font-extrabold">{rs(ticket.total, false)}</p>
              {ticket.duplicate && <p className="text-xs text-[#94600a]">This ticket had already been saved; it was not recorded twice.</p>}
            </div>
            <Button className="mt-4 w-full" onClick={next}>New ticket</Button>
          </Card>
        ) : (
          <Card>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="From stage">
                <Select value={fromStage ?? ''} onChange={(e) => setFrom(e.target.value ? Number(e.target.value) : '')}>
                  <option value="">Select…</option>
                  {activeStages(d.route).map((s) => <option key={s.id} value={s.id}>{s.stage_order}. {s.name}</option>)}
                </Select>
              </Field>
              <Field label="To stage">
                <Select value={to} onChange={(e) => setTo(e.target.value ? Number(e.target.value) : '')}>
                  <option value="">Select…</option>
                  {activeStages(d.route).map((s) => <option key={s.id} value={s.id}>{s.stage_order}. {s.name}</option>)}
                </Select>
              </Field>
              <Field label="Fare per passenger (Rs.)" hint={tableFare !== null ? `Fare table: ${rs(tableFare, false)}` : to ? 'No fare in the table for this pair; enter the amount charged.' : undefined}>
                <Input inputMode="numeric" value={fare} onChange={(e) => setFare(e.target.value.replace(/\D/g, ''))} />
              </Field>
              <Field label="Passengers"><Input inputMode="numeric" value={count} onChange={(e) => setCount(e.target.value.replace(/\D/g, ''))} /></Field>
            </div>
            <Field label="Note (optional)" className="mt-3"><Input value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} /></Field>
            {tableFare !== null && fare && fareValue !== tableFare && <Alert tone="warning" className="mt-3">The amount differs from the fare table ({rs(tableFare, false)}). Both are recorded for the owner’s report.</Alert>}
            {error && <Alert tone="error" className="mt-3">{error} Pressing Record again is safe — it will not create a duplicate.</Alert>}
            <div className="mt-4 flex items-center justify-between">
              <p className="text-lg font-extrabold">Total {valid ? rs(fareValue * Number(count), false) : '—'}</p>
              <Button busy={busy} disabled={!valid} onClick={submit}>Record ticket</Button>
            </div>
          </Card>
        )}
      </Loadable>
    </div>
  );
}
