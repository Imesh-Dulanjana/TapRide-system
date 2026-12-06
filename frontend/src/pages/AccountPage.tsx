import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, errorText } from '../lib/api';
import { useAuth } from '../lib/auth';
import { ROLE_HOME, ROLE_LABEL, type LoginResponse } from '../lib/types';
import { Alert, Button, Card, Field, Input, PageHeader } from '../components/ui';
import ConnectionBanner from '../components/ConnectionBanner';

export function ChangePasswordForm({ forced = false }: { forced?: boolean }) {
  const { acceptSession, user } = useAuth();
  const navigate = useNavigate();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setOk(false);
    if (next !== confirm) {
      setError('New passwords do not match.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      // The server revokes older sessions and returns a fresh token.
      const res = await api.post<LoginResponse>('/api/v1/auth/password/change', { current_password: current, new_password: next });
      if (res?.access_token) acceptSession(res);
      setCurrent('');
      setNext('');
      setConfirm('');
      setOk(true);
      if (forced && user) navigate(ROLE_HOME[res?.user?.role ?? user.role], { replace: true });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="max-w-md space-y-3">
      <Alert tone="error">{error}</Alert>
      {ok && <Alert tone="success">Password changed. Other devices have been signed out.</Alert>}
      <Field label={forced ? 'Temporary password' : 'Current password'}>
        <Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
      </Field>
      <Field label="New password" hint="At least 8 characters with a letter and a number.">
        <Input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
      </Field>
      <Field label="Confirm new password">
        <Input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      </Field>
      <Button type="submit" busy={busy} disabled={!current || !next}>Change password</Button>
    </form>
  );
}

export function ProfileDetails() {
  const { user } = useAuth();
  if (!user) return null;
  const rows: [string, string | null | undefined][] = [
    ['Name', user.full_name],
    ['Role', ROLE_LABEL[user.role]],
    ['Mobile', user.mobile],
    ['NIC', user.nic],
    ['Email', user.email],
  ];
  if (user.owner) rows.push(['Business', user.owner.business_name], ['Approval status', user.owner.status]);
  if (user.crew?.license_number) rows.push(['Licence', user.crew.license_number]);
  return (
    <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
      {rows.map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs font-bold uppercase tracking-wide text-[#6e7a91]">{k}</dt>
          <dd className="font-semibold">{v || '—'}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function AccountPage() {
  return (
    <div className="max-w-3xl space-y-5">
      <PageHeader title="Account" subtitle="Mobile and NIC are shown masked; they are stored encrypted." />
      <Card title="Profile"><ProfileDetails /></Card>
      <Card title="Change password"><ChangePasswordForm /></Card>
    </div>
  );
}

/** Shown after signing in with a temporary password issued by an owner or administrator. */
export function ForcedPasswordChange() {
  const { signOut, user } = useAuth();
  if (!user) return null;
  return (
    <div className="min-h-screen bg-[#f5f8fd]">
      <ConnectionBanner />
      <div className="mx-auto max-w-md px-4 py-12">
        <Card title="Choose a new password" subtitle={`Signed in as ${user.full_name}. You were given a temporary password; set your own to continue.`}>
          <ChangePasswordForm forced />
          <button type="button" onClick={signOut} className="mt-4 text-sm font-bold text-[#2156e8]">Sign out</button>
        </Card>
      </div>
    </div>
  );
}
