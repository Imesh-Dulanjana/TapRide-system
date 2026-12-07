import { useState } from 'react';
import { api, errorText } from '../../lib/api';
import { dateOnly } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import { Alert, Button, Card, Field, Loadable, Modal, PageHeader, Select, StatusBadge, Table, Tabs, Td, Textarea } from '../../components/ui';

interface Owner {
  id: number; business_name: string; brn: string | null; status: string; review_note: string | null;
  owner_name: string; email: string | null; mobile: string; nic: string; account_status: string; bus_count: number; created_at: string;
}
interface AdminBus {
  id: number; plate_number: string; chassis_number: string; seat_capacity: number; status: string; review_note: string | null;
  owner: { id: number; business_name: string; status: string }; route: { id: number; route_code: string; name: string } | null; created_at: string;
}

type Decision = 'approve' | 'reject' | 'suspend' | 'reinstate';
const ACTIONS: Record<string, Decision[]> = {
  pending: ['approve', 'reject'],
  approved: ['suspend'],
  active: ['suspend'],
  suspended: ['reinstate'],
  rejected: ['approve'],
  inactive: ['suspend'],
};

/** FR-26 / FR-20: approve operators and buses. */
export default function ApprovalsPage() {
  const [tab, setTab] = useState<'owners' | 'buses'>('owners');
  const [status, setStatus] = useState('pending');
  const owners = useApi(() => api.get<{ items: Owner[] }>('/api/v1/admin/owners', { status: status || null }), [status]);
  const buses = useApi(() => api.get<{ items: AdminBus[] }>('/api/v1/admin/buses', { status: status || null }), [status]);
  const [review, setReview] = useState<{ kind: 'owners' | 'buses'; id: number; label: string; decision: Decision } | null>(null);

  const statuses = tab === 'owners' ? ['pending', 'approved', 'rejected', 'suspended'] : ['pending', 'active', 'inactive', 'rejected', 'suspended'];

  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <PageHeader title="Approvals" subtitle="Operators must be approved before they register buses; buses must be approved before carrying passengers." />
      <div className="flex flex-wrap items-end gap-4">
        <Tabs value={tab} onChange={(t) => { setTab(t); setStatus('pending'); }} options={[{ value: 'owners', label: 'Bus operators' }, { value: 'buses', label: 'Buses' }]} />
        <Field label="Status" className="mb-4 w-44">
          <Select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {statuses.map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        </Field>
      </div>
      <Card>
        {tab === 'owners' ? (
          <Loadable state={owners}>
            {(d) => (
              <Table head={['Business', 'Owner', 'Contact', 'Buses', 'Status', '']} empty={!d.items.length}>
                {d.items.map((o) => (
                  <tr key={o.id}>
                    <Td><b>{o.business_name}</b><p className="text-xs text-[#6e7a91]">BRN {o.brn ?? '—'} · since {dateOnly(o.created_at)}</p></Td>
                    <Td>{o.owner_name}<p className="text-xs text-[#6e7a91]">NIC {o.nic}</p></Td>
                    <Td className="text-xs">{o.mobile}<br />{o.email ?? '—'}</Td>
                    <Td>{o.bus_count}</Td>
                    <Td><StatusBadge status={o.status} />{o.account_status !== 'active' && <p className="mt-1 text-xs text-[#94600a]">Account {o.account_status.replace('_', ' ')}</p>}{o.review_note && <p className="mt-1 max-w-[200px] text-xs text-[#6e7a91]">{o.review_note}</p>}</Td>
                    <Td className="whitespace-nowrap text-right">
                      {(ACTIONS[o.status] ?? []).map((a) => (
                        <Button key={a} size="sm" className="ml-1" variant={a === 'approve' || a === 'reinstate' ? 'success' : 'danger'} onClick={() => setReview({ kind: 'owners', id: o.id, label: o.business_name, decision: a })}>{a}</Button>
                      ))}
                    </Td>
                  </tr>
                ))}
              </Table>
            )}
          </Loadable>
        ) : (
          <Loadable state={buses}>
            {(d) => (
              <Table head={['Bus', 'Operator', 'Route', 'Seats', 'Status', '']} empty={!d.items.length}>
                {d.items.map((b) => (
                  <tr key={b.id}>
                    <Td><b>{b.plate_number}</b><p className="text-xs text-[#6e7a91]">{b.chassis_number}</p></Td>
                    <Td>{b.owner.business_name}<p className="text-xs"><StatusBadge status={b.owner.status} /></p></Td>
                    <Td>{b.route ? `${b.route.route_code} · ${b.route.name}` : '—'}</Td>
                    <Td>{b.seat_capacity}</Td>
                    <Td><StatusBadge status={b.status} />{b.review_note && <p className="mt-1 max-w-[200px] text-xs text-[#6e7a91]">{b.review_note}</p>}</Td>
                    <Td className="whitespace-nowrap text-right">
                      {(ACTIONS[b.status] ?? []).map((a) => (
                        <Button key={a} size="sm" className="ml-1" variant={a === 'approve' || a === 'reinstate' ? 'success' : 'danger'} onClick={() => setReview({ kind: 'buses', id: b.id, label: b.plate_number, decision: a })}>{a}</Button>
                      ))}
                    </Td>
                  </tr>
                ))}
              </Table>
            )}
          </Loadable>
        )}
      </Card>
      {review && <ReviewModal review={review} onClose={() => setReview(null)} onDone={() => { setReview(null); owners.reload(); buses.reload(); }} />}
    </div>
  );
}

function ReviewModal({ review, onClose, onDone }: {
  review: { kind: 'owners' | 'buses'; id: number; label: string; decision: Decision }; onClose: () => void; onDone: () => void;
}) {
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const needsNote = review.decision === 'reject' || review.decision === 'suspend';
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/api/v1/admin/${review.kind}/${review.id}/review`, { decision: review.decision, note: note.trim() || null });
      onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title={`${review.decision[0].toUpperCase()}${review.decision.slice(1)} ${review.label}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} disabled={needsNote && !note.trim()} variant={needsNote ? 'danger' : 'success'} onClick={submit}>Confirm</Button></>}>
      <Alert tone="error">{error}</Alert>
      {review.kind === 'owners' && review.decision === 'suspend' && <Alert tone="warning" className="mb-3">Suspending an operator also suspends their active buses.</Alert>}
      <Field label={needsNote ? 'Reason (sent to the owner and kept in the audit log)' : 'Note (optional)'}>
        <Textarea rows={3} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </Field>
    </Modal>
  );
}
