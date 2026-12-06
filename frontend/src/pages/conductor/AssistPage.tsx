import { useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { api, errorText } from '../../lib/api';
import { rs } from '../../lib/format';
import type { JourneyPayload } from '../../lib/types';
import QrScanner from '../../components/QrScanner';
import { Alert, Button, Card, Field, Input, Loadable, PageHeader, Select, Spinner, Tabs } from '../../components/ui';
import { activeStages, useConductorDashboard } from './useConductor';

interface AssistResult {
  action: 'entry' | 'exit';
  passenger: { name: string };
  journey: JourneyPayload;
  available_balance: number;
  exception: { type: string; message: string } | null;
}

/** FR-13 / UC-04 conductor-assisted scan, and the NIC + pass key fallback. */
export default function AssistPage() {
  const dash = useConductorDashboard();
  const [method, setMethod] = useState<'qr' | 'nic'>('qr');
  const [action, setAction] = useState<'entry' | 'exit'>('entry');
  const [stageId, setStageId] = useState<number | ''>('');
  const [nic, setNic] = useState('');
  const [passKey, setPassKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AssistResult | null>(null);

  const stage = stageId === '' ? dash.data?.bus?.current_stage_id ?? null : stageId;

  const send = async (path: string, body: Record<string, unknown>) => {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.post<AssistResult>(path, { action, stage_id: stage, ...body }));
      setPassKey('');
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-xl">
      <PageHeader title="Assist a passenger" subtitle="Record entry or exit when the passenger cannot scan the bus QR." />
      <Loadable state={dash}>
        {(d) => !d.assigned || !d.route ? <Alert tone="warning">You are not assigned to a bus today.</Alert> : result ? (
          <Card>
            {result.exception ? (
              <Alert tone="warning"><b>{result.passenger.name}: sent for review.</b> {result.exception.message} The hold stays reserved; nothing was charged.</Alert>
            ) : (
              <div className="text-center">
                <CheckCircle2 className="mx-auto h-12 w-12 text-[#13955a]" />
                <h2 className="mt-2 text-xl font-extrabold">{result.action === 'entry' ? 'Entry recorded' : `Fare ${rs(result.journey.fare_amount)}`}</h2>
                <p className="text-sm text-[#6e7a91]">
                  {result.passenger.name} · {result.journey.entry_stage.name}
                  {result.journey.exit_stage && ` → ${result.journey.exit_stage.name}`}
                </p>
                {result.action === 'entry' && <p className="mt-1 text-sm">Maximum fare held: <b>{rs(result.journey.hold_amount)}</b></p>}
              </div>
            )}
            <Button className="mt-4 w-full" onClick={() => setResult(null)}>Next passenger</Button>
          </Card>
        ) : (
          <Card>
            <Tabs value={action} onChange={setAction} options={[{ value: 'entry', label: 'Boarding (entry)' }, { value: 'exit', label: 'Getting off (exit)' }]} />
            <Field label="Stage" hint="Defaults to the bus’s current stage.">
              <Select value={stage ?? ''} onChange={(e) => setStageId(e.target.value ? Number(e.target.value) : '')}>
                <option value="">Select stage…</option>
                {activeStages(d.route).map((s) => <option key={s.id} value={s.id}>{s.stage_order}. {s.name}</option>)}
              </Select>
            </Field>
            <div className="mt-4">
              <Tabs value={method} onChange={setMethod} options={[{ value: 'qr', label: 'Scan wallet QR' }, { value: 'nic', label: 'NIC + pass key' }]} />
            </div>
            {error && <Alert tone="error" className="mb-3">{error}</Alert>}
            {method === 'qr' ? (
              busy ? <Spinner label="Recording…" /> : (
                <QrScanner label="Scan the passenger’s wallet QR" paused={busy || !stage} onResult={(text) => send('/api/v1/conductor/assist/qr', { passenger_qr: text })} />
              )
            ) : (
              <div className="space-y-3">
                <Field label="Passenger NIC"><Input value={nic} onChange={(e) => setNic(e.target.value)} autoComplete="off" /></Field>
                <Field label="Pass key (entered by the passenger)"><Input type="password" inputMode="numeric" maxLength={6} value={passKey} onChange={(e) => setPassKey(e.target.value.replace(/\D/g, ''))} autoComplete="off" /></Field>
                <Button busy={busy} disabled={!nic.trim() || passKey.length < 4 || !stage} onClick={() => send('/api/v1/conductor/assist/pass-key', { nic: nic.trim(), pass_key: passKey })}>
                  Record {action}
                </Button>
              </div>
            )}
          </Card>
        )}
      </Loadable>
    </div>
  );
}
