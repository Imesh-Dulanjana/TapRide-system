import { useState } from 'react';
import { Plus } from 'lucide-react';
import { api, errorText } from '../../lib/api';
import { useAuth } from '../../lib/auth';
import { dateOnly, todayLocal } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import { Alert, Button, Card, Field, Input, Loadable, Modal, PageHeader, Select, StatusBadge, Table, Td } from '../../components/ui';
import type { OwnerBus } from './FleetPage';

interface Crew {
  id: number;
  user_id: number;
  full_name: string;
  mobile: string;
  role: 'conductor' | 'driver';
  license_number: string | null;
  status: string;
  must_change_password: boolean;
  assignments: { id: number; bus_id: number; plate_number: string; assigned_from: string; assigned_to: string | null; shift: string | null }[];
}

export default function CrewPage() {
  const { user } = useAuth();
  const approved = user?.owner?.status === 'approved';
  const crew = useApi(() => api.get<{ items: Crew[] }>('/api/v1/owner/crew'));
  const buses = useApi(() => api.get<{ items: OwnerBus[] }>('/api/v1/owner/buses'));
  const [adding, setAdding] = useState(false);
  const [assigning, setAssigning] = useState<Crew | null>(null);
  const [secret, setSecret] = useState<{ name: string; mobile?: string; password: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const resetPassword = async (c: Crew) => {
    if (!window.confirm(`Issue a new temporary password for ${c.full_name}? Their current sessions end.`)) return;
    setError(null);
    try {
      const r = await api.post<{ temporary_password: string }>(`/api/v1/owner/crew/${c.id}/reset-password`);
      setSecret({ name: c.full_name, password: r.temporary_password });
      crew.reload();
    } catch (err) {
      setError(errorText(err));
    }
  };

  const endAssignment = async (assignmentId: number) => {
    setError(null);
    try {
      await api.post(`/api/v1/owner/assignments/${assignmentId}/end`, { end_date: todayLocal() });
      crew.reload();
      buses.reload();
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <PageHeader title="Crew" subtitle="Create conductor and driver accounts and assign them to buses." actions={<Button disabled={!approved} onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add crew member</Button>} />
      {!approved && <Alert tone="warning">Your operator account must be approved before you can add crew.</Alert>}
      <Alert tone="error" onClose={() => setError(null)}>{error}</Alert>
      <Card>
        <Loadable state={crew}>
          {(d) => (
            <Table head={['Name', 'Role', 'Mobile', 'Status', 'Assignments', '']} empty={!d.items.length}>
              {d.items.map((c) => {
                const current = c.assignments.filter((a) => !a.assigned_to || a.assigned_to >= todayLocal());
                return (
                  <tr key={c.id}>
                    <Td><b>{c.full_name}</b>{c.license_number && <p className="text-xs text-[#6e7a91]">Licence {c.license_number}</p>}</Td>
                    <Td className="capitalize">{c.role}</Td>
                    <Td>{c.mobile}</Td>
                    <Td><StatusBadge status={c.status} />{c.must_change_password && <p className="mt-1 text-xs text-[#94600a]">Must set own password</p>}</Td>
                    <Td>
                      {current.length ? current.map((a) => (
                        <p key={a.id} className="text-xs">
                          {a.plate_number} · {dateOnly(a.assigned_from)}–{a.assigned_to ? dateOnly(a.assigned_to) : 'ongoing'}{a.shift ? ` · ${a.shift}` : ''}{' '}
                          {approved && !a.assigned_to && <button type="button" className="font-bold text-[#c62828]" onClick={() => endAssignment(a.id)}>End</button>}
                        </p>
                      )) : <span className="text-xs text-[#6e7a91]">Not assigned</span>}
                    </Td>
                    <Td className="whitespace-nowrap text-right">
                      <Button size="sm" variant="secondary" disabled={!approved} onClick={() => setAssigning(c)}>Assign</Button>{' '}
                      <Button size="sm" variant="ghost" disabled={!approved} onClick={() => resetPassword(c)}>Reset password</Button>
                    </Td>
                  </tr>
                );
              })}
            </Table>
          )}
        </Loadable>
      </Card>
      {adding && <CrewForm onClose={() => setAdding(false)} onCreated={(name, mobile, password) => { setAdding(false); setSecret({ name, mobile, password }); crew.reload(); }} />}
      {assigning && <AssignForm crew={assigning} buses={(buses.data?.items ?? []).filter((b) => b.status === 'active')} onClose={() => setAssigning(null)} onSaved={() => { setAssigning(null); crew.reload(); buses.reload(); }} />}
      {secret && (
        <Modal open title="Temporary password" onClose={() => setSecret(null)} footer={<Button onClick={() => setSecret(null)}>I have shared it</Button>}>
          <p className="text-sm">Give this one-time password to <b>{secret.name}</b>{secret.mobile && <> (signs in with mobile {secret.mobile})</>}. It is shown only once; they must choose their own password at first sign-in.</p>
          <p className="mt-3 rounded-xl bg-[#f5f8fd] p-3 text-center font-mono text-lg font-bold tracking-wider">{secret.password}</p>
        </Modal>
      )}
    </div>
  );
}

function CrewForm({ onClose, onCreated }: { onClose: () => void; onCreated: (name: string, mobile: string, password: string) => void }) {
  const [form, setForm] = useState({ full_name: '', mobile: '', nic: '', role: 'conductor', license_number: '', email: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ temporary_password: string }>('/api/v1/owner/crew', {
        full_name: form.full_name.trim(), mobile: form.mobile.trim(), nic: form.nic.trim(), role: form.role,
        license_number: form.role === 'driver' ? form.license_number.trim() || null : null,
        email: form.email.trim() || null,
      });
      onCreated(form.full_name.trim(), form.mobile.trim(), r.temporary_password);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title="Add crew member" onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} disabled={!form.full_name || !form.mobile || !form.nic} onClick={save}>Create account</Button></>}>
      <div className="space-y-3">
        <Alert tone="error">{error}</Alert>
        <Field label="Role">
          <Select value={form.role} onChange={set('role')}><option value="conductor">Conductor</option><option value="driver">Driver</option></Select>
        </Field>
        <Field label="Full name"><Input value={form.full_name} onChange={set('full_name')} /></Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Mobile number"><Input inputMode="tel" value={form.mobile} onChange={set('mobile')} /></Field>
          <Field label="NIC"><Input value={form.nic} onChange={set('nic')} /></Field>
        </div>
        {form.role === 'driver' && <Field label="Driving licence number"><Input value={form.license_number} onChange={set('license_number')} /></Field>}
        <Field label="Email (optional)"><Input type="email" value={form.email} onChange={set('email')} /></Field>
      </div>
    </Modal>
  );
}

function AssignForm({ crew, buses, onClose, onSaved }: { crew: Crew; buses: OwnerBus[]; onClose: () => void; onSaved: () => void }) {
  const [busId, setBusId] = useState<number | ''>('');
  const [from, setFrom] = useState(todayLocal());
  const [to, setTo] = useState('');
  const [shift, setShift] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post('/api/v1/owner/assignments', { crew_id: crew.id, bus_id: busId, assigned_from: from, assigned_to: to || null, shift_label: shift.trim() || null });
      onSaved();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title={`Assign ${crew.full_name}`} onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} disabled={!busId || !from} onClick={save}>Assign</Button></>}>
      <div className="space-y-3">
        <Alert tone="error">{error}</Alert>
        <Field label="Bus (approved buses only)">
          <Select value={busId} onChange={(e) => setBusId(e.target.value ? Number(e.target.value) : '')}>
            <option value="">Select bus…</option>
            {buses.map((b) => <option key={b.id} value={b.id}>{b.plate_number}{b.route ? ` · ${b.route.route_code}` : ''}</option>)}
          </Select>
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="From"><Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
          <Field label="To (optional)"><Input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></Field>
        </div>
        <Field label="Shift (optional)" hint="e.g. 06:00-14:00"><Input value={shift} onChange={(e) => setShift(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}
