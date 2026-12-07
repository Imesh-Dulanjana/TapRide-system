import { useState } from 'react';
import { api, errorText } from '../../lib/api';
import { dateTime, METHOD_LABEL, rs, titleCase } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import type { JourneyPayload } from '../../lib/types';
import { Alert, Button, Card, Field, Input, Loadable, Modal, PageHeader, Select, StatusBadge, Table, Tabs, Td, Textarea } from '../../components/ui';

interface Case {
  id: number;
  case_type: 'missed_exit' | 'fare_dispute' | 'fare_unavailable' | 'same_stage_exit';
  status: 'open' | 'resolved' | 'rejected';
  description: string | null;
  resolution: string | null;
  resolution_note: string | null;
  refund_amount: number | null;
  created_at: string;
  resolved_at: string | null;
  passenger: { name: string; mobile: string };
  journey: JourneyPayload;
  route_stages: { id: number; name: string }[];
}

/** FR-33: journeys needing review. Holds stay reserved until an administrator decides. */
export default function ExceptionsPage() {
  const [status, setStatus] = useState<'open' | 'resolved' | 'rejected' | 'all'>('open');
  const state = useApi(() => api.get<{ items: Case[] }>('/api/v1/admin/exceptions', { status }), [status]);
  const [selected, setSelected] = useState<Case | null>(null);

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader title="Exceptions & disputes" subtitle="Open journeys past the time limit, journeys without a fare, same-stage exits and passenger disputes." />
      <Tabs value={status} onChange={setStatus} options={[{ value: 'open', label: 'Open' }, { value: 'resolved', label: 'Resolved' }, { value: 'rejected', label: 'Rejected' }, { value: 'all', label: 'All' }]} />
      <Card>
        <Loadable state={state}>
          {(d) => (
            <Table head={['Raised', 'Type', 'Passenger', 'Journey', 'Held / charged', 'Status', '']} empty={!d.items.length}>
              {d.items.map((c) => (
                <tr key={c.id}>
                  <Td className="whitespace-nowrap">{dateTime(c.created_at)}</Td>
                  <Td>{titleCase(c.case_type)}</Td>
                  <Td>{c.passenger.name}<p className="text-xs text-[#6e7a91]">{c.passenger.mobile}</p></Td>
                  <Td className="text-xs">{c.journey.route.route_code} · bus {c.journey.bus?.plate_number}<br />{c.journey.entry_stage.name} → {c.journey.exit_stage?.name ?? '?'}</Td>
                  <Td className="text-xs">Hold {rs(c.journey.hold_amount, false)}<br />Fare {rs(c.journey.fare_amount, false)}</Td>
                  <Td><StatusBadge status={c.status} />{c.resolution && <p className="text-xs text-[#6e7a91]">{c.resolution}</p>}</Td>
                  <Td className="text-right"><Button size="sm" variant={c.status === 'open' ? 'primary' : 'secondary'} onClick={() => setSelected(c)}>{c.status === 'open' ? 'Review' : 'View'}</Button></Td>
                </tr>
              ))}
            </Table>
          )}
        </Loadable>
      </Card>
      {selected && <ResolveModal c={selected} onClose={() => setSelected(null)} onDone={() => { setSelected(null); state.reload(); }} />}
    </div>
  );
}

function ResolveModal({ c, onClose, onDone }: { c: Case; onClose: () => void; onDone: () => void }) {
  const dispute = c.case_type === 'fare_dispute';
  const [action, setAction] = useState<string>(dispute ? 'refund' : 'charge');
  const [exitStage, setExitStage] = useState<number | ''>(c.journey.exit_stage?.id ?? '');
  const [fare, setFare] = useState('');
  const [refund, setRefund] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const j = c.journey;

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/api/v1/admin/exceptions/${c.id}/resolve`, {
        action,
        exit_stage_id: action === 'charge' ? exitStage || null : null,
        fare_amount: action === 'charge' && fare ? Number(fare) : null,
        refund_amount: action === 'refund' ? Number(refund) : null,
        note: note.trim(),
      });
      onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const open = c.status === 'open';
  return (
    <Modal open wide title={`${titleCase(c.case_type)} · case #${c.id}`} onClose={onClose}
      footer={open ? <><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} disabled={note.trim().length < 3 || (action === 'charge' && !exitStage) || (action === 'refund' && !(Number(refund) > 0))} onClick={submit}>Resolve</Button></> : <Button onClick={onClose}>Close</Button>}>
      <div className="space-y-3 text-sm">
        <Alert tone="error">{error}</Alert>
        <dl className="grid grid-cols-2 gap-2 rounded-xl bg-[#f5f8fd] p-3 sm:grid-cols-3">
          <div><dt className="text-xs text-[#6e7a91]">Passenger</dt><dd className="font-bold">{c.passenger.name}</dd></div>
          <div><dt className="text-xs text-[#6e7a91]">Route / bus</dt><dd className="font-bold">{j.route.route_code} · {j.bus?.plate_number}</dd></div>
          <div><dt className="text-xs text-[#6e7a91]">Status</dt><dd><StatusBadge status={j.status} /></dd></div>
          <div><dt className="text-xs text-[#6e7a91]">Boarded</dt><dd>{j.entry_stage.name}<br />{dateTime(j.entry_time)} · {METHOD_LABEL[j.entry_method] ?? j.entry_method}</dd></div>
          <div><dt className="text-xs text-[#6e7a91]">Exit</dt><dd>{j.exit_stage?.name ?? 'Not recorded'}<br />{dateTime(j.exit_time)}</dd></div>
          <div><dt className="text-xs text-[#6e7a91]">Hold / fare</dt><dd>{rs(j.hold_amount)} / {rs(j.fare_amount)}</dd></div>
        </dl>
        {c.description && <p><b>Details:</b> {c.description}</p>}
        {!open && <Alert tone="info">Resolved {dateTime(c.resolved_at)}: {c.resolution}{c.refund_amount ? ` (${rs(c.refund_amount)})` : ''}. {c.resolution_note}</Alert>}
        {open && (
          <>
            <Tabs value={action} onChange={setAction} options={dispute
              ? [{ value: 'refund', label: 'Refund to wallet' }, { value: 'reject', label: 'Reject dispute' }]
              : [{ value: 'charge', label: 'Charge a fare' }, { value: 'release', label: 'Release hold (no charge)' }]} />
            {action === 'charge' && (
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Exit stage">
                  <Select value={exitStage} onChange={(e) => setExitStage(e.target.value ? Number(e.target.value) : '')}>
                    <option value="">Select…</option>
                    {c.route_stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </Select>
                </Field>
                <Field label="Fare (Rs., optional)" hint={`Blank = fare table amount. Cannot exceed the hold (${rs(j.hold_amount, false)}).`}>
                  <Input inputMode="numeric" value={fare} onChange={(e) => setFare(e.target.value.replace(/\D/g, ''))} />
                </Field>
              </div>
            )}
            {action === 'refund' && (
              <Field label="Refund amount (Rs.)" hint={`At most the fare charged (${rs(j.fare_amount, false)}).`}>
                <Input inputMode="numeric" value={refund} onChange={(e) => setRefund(e.target.value.replace(/\D/g, ''))} />
              </Field>
            )}
            <Field label="Resolution note (audit log)"><Textarea rows={2} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} /></Field>
          </>
        )}
      </div>
    </Modal>
  );
}
