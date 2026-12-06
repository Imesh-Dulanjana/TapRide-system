import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api, errorText } from '../../lib/api';
import { useAuth } from '../../lib/auth';
import { Alert, Button, Card, Field, Input, PageHeader } from '../../components/ui';
import { ChangePasswordForm, ProfileDetails } from '../AccountPage';

export default function ProfilePage() {
  const { user, refreshUser } = useAuth();
  const [key, setKey] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState(false);

  const save = async () => {
    setOk(false);
    if (key !== confirm) {
      setError('The pass keys do not match.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.put('/api/v1/passenger/pass-key', { pass_key: key });
      setKey('');
      setConfirm('');
      setOk(true);
      await refreshUser();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <PageHeader title="Profile" />
      <Card title="Your details"><ProfileDetails /></Card>
      <Card title="Wallet QR" subtitle="For conductor-assisted boarding when you can’t scan.">
        <Link to="/passenger/wallet-qr"><Button variant="secondary">Show my wallet QR</Button></Link>
      </Card>
      <Card
        title="NIC pass key"
        subtitle="If your phone is unavailable, the conductor can find your wallet with your NIC and this 4–6 digit pass key. Five wrong attempts lock it for 15 minutes."
      >
        <p className="mb-3 text-sm">Status: <b>{user?.passenger?.has_pass_key ? 'Pass key set' : 'Not set'}</b></p>
        <div className="grid max-w-md gap-3 sm:grid-cols-2">
          <Field label="New pass key"><Input type="password" inputMode="numeric" maxLength={6} value={key} onChange={(e) => setKey(e.target.value.replace(/\D/g, ''))} /></Field>
          <Field label="Repeat pass key"><Input type="password" inputMode="numeric" maxLength={6} value={confirm} onChange={(e) => setConfirm(e.target.value.replace(/\D/g, ''))} /></Field>
        </div>
        {error && <Alert tone="error" className="mt-3">{error}</Alert>}
        {ok && <Alert tone="success" className="mt-3">Pass key saved.</Alert>}
        <Button className="mt-3" busy={busy} disabled={key.length < 4} onClick={save}>Save pass key</Button>
      </Card>
      <Card title="Change password"><ChangePasswordForm /></Card>
    </div>
  );
}
