import { useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2 } from 'lucide-react';
import { api, errorText } from '../../lib/api';
import { rs } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import type { JourneyPayload, ReceiptInfo, WalletSnapshot } from '../../lib/types';
import QrScanner from '../../components/QrScanner';
import { Alert, Button, Card, Field, PageHeader, Select, Spinner } from '../../components/ui';

interface Preview {
  kind: 'entry' | 'exit';
  static: boolean;
  stage_id: number | null;
  suggested_stage_id: number | null;
  bus: { id: number; plate_number: string };
  route: { id: number; route_code: string; name: string; stages: { id: number; name: string; stage_order: number }[] } | null;
}

interface EntryResult { journey: JourneyPayload; wallet: WalletSnapshot }
interface ExitResult {
  journey: JourneyPayload;
  wallet: WalletSnapshot;
  exception: { id: number; type: string; message: string } | null;
  receipt: ReceiptInfo | null;
}

type Outcome = { kind: 'entry'; data: EntryResult } | { kind: 'exit'; data: ExitResult };

export default function ScanPage() {
  const active = useApi(() => api.get<{ journey: JourneyPayload | null }>('/api/v1/passenger/journeys/active'));
  const [token, setToken] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [stageId, setStageId] = useState<number | ''>('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);

  const reset = () => {
    setToken(null);
    setPreview(null);
    setStageId('');
    setError(null);
    setOutcome(null);
    active.reload();
  };

  const onScan = async (text: string) => {
    if (busy || preview) return;
    setBusy(true);
    setError(null);
    try {
      const p = await api.post<Preview>('/api/v1/passenger/scan/preview', { qr_token: text });
      setToken(text);
      setPreview(p);
      setStageId(p.suggested_stage_id ?? '');
      if (!p.static) await submit(text, p, null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const submit = async (qr: string, p: Preview, stage: number | null) => {
    setBusy(true);
    setError(null);
    try {
      const body = { qr_token: qr, stage_id: p.static ? stage : null };
      if (p.kind === 'entry') {
        setOutcome({ kind: 'entry', data: await api.post<EntryResult>('/api/v1/passenger/journeys/entry', body) });
      } else {
        setOutcome({ kind: 'exit', data: await api.post<ExitResult>('/api/v1/passenger/journeys/exit', body) });
      }
    } catch (err) {
      setError(errorText(err));
      // A dynamic QR expires quickly; the passenger scans again.
      if (!p.static) {
        setPreview(null);
        setToken(null);
      }
    } finally {
      setBusy(false);
    }
  };

  const open = active.data?.journey;

  return (
    <div className="mx-auto max-w-xl">
      <PageHeader
        title={open ? 'Scan Exit QR' : 'Scan Entry QR'}
        subtitle={open ? `Journey open from ${open.entry_stage.name}. Scan the Exit QR when you get off.` : 'Scan the Entry QR on the conductor’s device or inside the bus.'}
      />
      {outcome ? (
        <OutcomeCard outcome={outcome} onDone={reset} />
      ) : (
        <Card>
          {error && <Alert tone="error" className="mb-3">{error}</Alert>}
          {preview?.static ? (
            <div className="space-y-4">
              <p className="text-sm">
                Printed {preview.kind === 'entry' ? 'Entry' : 'Exit'} QR for bus <b>{preview.bus.plate_number}</b>
                {preview.route && <> on <b>{preview.route.route_code}</b> {preview.route.name}</>}.
              </p>
              <Field label={preview.kind === 'entry' ? 'Where are you boarding?' : 'Where are you getting off?'} hint="Printed QR codes don’t know the bus position, so choose your stage.">
                <Select value={stageId} onChange={(e) => setStageId(e.target.value ? Number(e.target.value) : '')}>
                  <option value="">Select stage…</option>
                  {preview.route?.stages.map((s) => <option key={s.id} value={s.id}>{s.stage_order}. {s.name}</option>)}
                </Select>
              </Field>
              <div className="flex gap-2">
                <Button busy={busy} disabled={!stageId} onClick={() => token && submit(token, preview, Number(stageId))}>
                  {preview.kind === 'entry' ? 'Start journey' : 'End journey'}
                </Button>
                <Button variant="secondary" onClick={reset}>Cancel</Button>
              </div>
            </div>
          ) : busy ? (
            <Spinner label="Confirming with TapRide…" />
          ) : (
            <QrScanner onResult={onScan} paused={busy} />
          )}
        </Card>
      )}
    </div>
  );
}

function OutcomeCard({ outcome, onDone }: { outcome: Outcome; onDone: () => void }) {
  if (outcome.kind === 'entry') {
    const { journey, wallet } = outcome.data;
    return (
      <Card>
        <div className="text-center">
          <CheckCircle2 className="mx-auto h-12 w-12 text-[#13955a]" />
          <h2 className="mt-2 font-['Manrope',sans-serif] text-xl font-extrabold">Journey started</h2>
          <p className="mt-1 text-sm text-[#6e7a91]">{journey.route.route_code} · boarded at {journey.entry_stage.name} · bus {journey.bus?.plate_number}</p>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
          <div className="rounded-xl bg-[#f5f8fd] p-3"><dt className="text-xs text-[#6e7a91]">Maximum fare held</dt><dd className="font-bold">{rs(journey.hold_amount)}</dd></div>
          <div className="rounded-xl bg-[#f5f8fd] p-3"><dt className="text-xs text-[#6e7a91]">Available now</dt><dd className="font-bold">{rs(wallet.available_balance)}</dd></div>
        </dl>
        <p className="mt-3 text-xs text-[#6e7a91]">Only the fare for the stages you travel is charged when you scan the Exit QR; the rest of the hold is released.</p>
        <Button className="mt-4 w-full" onClick={onDone}>Done</Button>
      </Card>
    );
  }
  const { journey, wallet, exception, receipt } = outcome.data;
  if (exception) {
    return (
      <Card>
        <Alert tone="warning">
          <b>Journey sent for review.</b> {exception.message} Your hold of {rs(journey.hold_amount)} stays reserved until an administrator resolves it — no fare has been charged.
        </Alert>
        <Button className="mt-4 w-full" onClick={onDone}>OK</Button>
      </Card>
    );
  }
  return (
    <Card>
      <div className="text-center">
        <CheckCircle2 className="mx-auto h-12 w-12 text-[#13955a]" />
        <h2 className="mt-2 font-['Manrope',sans-serif] text-xl font-extrabold">Fare paid {rs(journey.fare_amount)}</h2>
        <p className="mt-1 text-sm text-[#6e7a91]">{journey.entry_stage.name} → {journey.exit_stage?.name}</p>
      </div>
      {receipt && (
        <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
          <div className="rounded-xl bg-[#f5f8fd] p-3"><dt className="text-xs text-[#6e7a91]">Hold released</dt><dd className="font-bold">{rs(receipt.released_amount)}</dd></div>
          <div className="rounded-xl bg-[#f5f8fd] p-3"><dt className="text-xs text-[#6e7a91]">Balance</dt><dd className="font-bold">{rs(wallet.balance)}</dd></div>
        </dl>
      )}
      <div className="mt-4 flex gap-2">
        <Link to={`/passenger/journeys/${journey.id}`} className="flex-1"><Button variant="secondary" className="w-full">View receipt</Button></Link>
        <Button className="flex-1" onClick={onDone}>Done</Button>
      </div>
    </Card>
  );
}
