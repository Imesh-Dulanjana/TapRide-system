import { useState } from 'react';
import { api, errorText } from '../../lib/api';
import { useAuth } from '../../lib/auth';
import { dateOnly, dateTime } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import { ROLE_LABEL, type Role } from '../../lib/types';
import { Alert, Button, Card, Field, Input, Loadable, Modal, PageHeader, Select, StatusBadge, Table, Td, Textarea } from '../../components/ui';

interface AdminUser {
  id: number; role: Role; full_name: string; email: string | null; mobile: string; nic: string | null;
  status: string; last_login_at: string | null; created_at: string;
}

/** FR-29: user accounts — search, suspend/reactivate and issue temporary passwords. */
export default function UsersPage() {
  const { user: me } = useAuth();
  const [role, setRole] = useState('');
  const [status, setStatus] = useState('');
  const [q, setQ] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const state = useApi(() => api.get<{ items: AdminUser[]; total: number; page: number; page_size: number }>('/api/v1/admin/users', { role: role || null, status: status || null, q: search || null, page }), [role, status, search, page]);
  const [target, setTarget] = useState<AdminUser | null>(null);
  const [secret, setSecret] = useState<{ name: string; password: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const resetPassword = async (u: AdminUser) => {
    if (!window.confirm(`Issue a temporary password for ${u.full_name}? Their sessions end immediately.`)) return;
    setError(null);
    try {
      const r = await api.post<{ temporary_password: string }>(`/api/v1/admin/users/${u.id}/reset-password`);
      setSecret({ name: u.full_name, password: r.temporary_password });
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader title="Users" subtitle="Mobile numbers and NICs are masked; they are stored encrypted." />
      <Card>
        <form className="grid gap-3 sm:grid-cols-[1fr_160px_200px_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(q.trim()); }}>
          <Field label="Search name or email"><Input value={q} onChange={(e) => setQ(e.target.value)} /></Field>
          <Field label="Role">
            <Select value={role} onChange={(e) => { setRole(e.target.value); setPage(1); }}>
              <option value="">All roles</option>
              {(Object.keys(ROLE_LABEL) as Role[]).map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
            </Select>
          </Field>
          <Field label="Status">
            <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
              <option value="">Any status</option>
              <option value="active">Active</option>
              <option value="suspended">Suspended</option>
              <option value="pending_verification">Pending verification</option>
            </Select>
          </Field>
          <Button type="submit">Search</Button>
        </form>
      </Card>
      <Alert tone="error" onClose={() => setError(null)}>{error}</Alert>
      <Card>
        <Loadable state={state}>
          {(d) => (
            <>
              <Table head={['Name', 'Role', 'Mobile / NIC', 'Email', 'Status', 'Last sign-in', '']} empty={!d.items.length}>
                {d.items.map((u) => (
                  <tr key={u.id}>
                    <Td><b>{u.full_name}</b><p className="text-xs text-[#6e7a91]">Joined {dateOnly(u.created_at)}</p></Td>
                    <Td>{ROLE_LABEL[u.role]}</Td>
                    <Td className="text-xs">{u.mobile}<br />{u.nic ?? '—'}</Td>
                    <Td className="text-xs">{u.email ?? '—'}</Td>
                    <Td><StatusBadge status={u.status} /></Td>
                    <Td className="text-xs">{dateTime(u.last_login_at)}</Td>
                    <Td className="whitespace-nowrap text-right">
                      {u.id !== me?.id && u.status !== 'pending_verification' && (
                        <Button size="sm" variant={u.status === 'active' ? 'danger' : 'success'} onClick={() => setTarget(u)}>{u.status === 'active' ? 'Suspend' : 'Reactivate'}</Button>
                      )}{' '}
                      {u.id !== me?.id && <Button size="sm" variant="ghost" onClick={() => resetPassword(u)}>Reset password</Button>}
                    </Td>
                  </tr>
                ))}
              </Table>
              <div className="mt-3 flex items-center justify-between text-sm">
                <span className="text-[#6e7a91]">{d.total} user(s)</span>
                <span className="flex gap-2">
                  <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                  <Button size="sm" variant="secondary" disabled={page * d.page_size >= d.total} onClick={() => setPage((p) => p + 1)}>Next</Button>
                </span>
              </div>
            </>
          )}
        </Loadable>
      </Card>
      {target && <StatusModal user={target} onClose={() => setTarget(null)} onDone={() => { setTarget(null); state.reload(); }} />}
      {secret && (
        <Modal open title="Temporary password" onClose={() => setSecret(null)} footer={<Button onClick={() => setSecret(null)}>Done</Button>}>
          <p className="text-sm">Give this one-time password to <b>{secret.name}</b> through a trusted channel. It is shown only once; they must change it at sign-in.</p>
          <p className="mt-3 rounded-xl bg-[#f5f8fd] p-3 text-center font-mono text-lg font-bold tracking-wider">{secret.password}</p>
        </Modal>
      )}
    </div>
  );
}

function StatusModal({ user, onClose, onDone }: { user: AdminUser; onClose: () => void; onDone: () => void }) {
  const next = user.status === 'active' ? 'suspended' : 'active';
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/api/v1/admin/users/${user.id}/status`, { status: next, reason: reason.trim() });
      onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title={`${next === 'suspended' ? 'Suspend' : 'Reactivate'} ${user.full_name}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button variant={next === 'suspended' ? 'danger' : 'success'} busy={busy} disabled={reason.trim().length < 3} onClick={submit}>Confirm</Button></>}>
      <Alert tone="error">{error}</Alert>
      {next === 'suspended' && <p className="mb-3 text-sm text-[#6e7a91]">The user is signed out everywhere and cannot sign in until reactivated.</p>}
      <Field label="Reason (recorded in the audit log)"><Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} /></Field>
    </Modal>
  );
}
