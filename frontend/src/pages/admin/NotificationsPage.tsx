import { useState } from 'react';
import { api, errorText } from '../../lib/api';
import { dateTime, titleCase } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import { Alert, Button, Card, Field, Loadable, PageHeader, Select, StatusBadge, Table, Td } from '../../components/ui';

interface Note {
  id: number; kind: string; recipient: string | null; subject: string; status: string;
  attempts: number; last_error: string | null; created_at: string; sent_at: string | null;
}

/** FR-34 / FR-35: transactional email log (Brevo). "sent" only after Brevo accepted the message. */
export default function NotificationsPage() {
  const [status, setStatus] = useState('');
  const state = useApi(() => api.get<{ items: Note[] }>('/api/v1/admin/notifications', { status: status || null }), [status]);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const retry = async (id: number) => {
    setBusyId(id);
    setError(null);
    try {
      await api.post(`/api/v1/admin/notifications/${id}/retry`);
      state.reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusyId(null);
    }
  };

  const notConfigured = state.data?.items.some((n) => n.status === 'not_configured');

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader title="Email notifications" subtitle="Receipts, top-up confirmations, low-balance and security emails sent through Brevo." />
      {notConfigured && <Alert tone="warning">Some emails were not sent because Brevo is not configured on the server (BREVO_API_KEY and EMAIL_SENDER_ADDRESS). Configure it, then retry.</Alert>}
      <Alert tone="error" onClose={() => setError(null)}>{error}</Alert>
      <Card>
        <Field label="Status" className="mb-3 max-w-xs">
          <Select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {['queued', 'sent', 'failed', 'not_configured', 'no_recipient'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
        </Field>
        <Loadable state={state}>
          {(d) => (
            <Table head={['Created', 'Type', 'Recipient', 'Subject', 'Status', 'Attempts', '']} empty={!d.items.length}>
              {d.items.map((n) => (
                <tr key={n.id}>
                  <Td className="whitespace-nowrap">{dateTime(n.created_at)}</Td>
                  <Td>{titleCase(n.kind)}</Td>
                  <Td className="text-xs">{n.recipient ?? '—'}</Td>
                  <Td>{n.subject}</Td>
                  <Td><StatusBadge status={n.status} />{n.last_error && <p className="mt-1 max-w-[240px] text-xs text-[#6e7a91]">{n.last_error}</p>}{n.sent_at && <p className="text-xs text-[#6e7a91]">{dateTime(n.sent_at)}</p>}</Td>
                  <Td>{n.attempts}</Td>
                  <Td className="text-right">{['failed', 'not_configured', 'queued'].includes(n.status) && <Button size="sm" variant="secondary" busy={busyId === n.id} onClick={() => retry(n.id)}>Retry</Button>}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Loadable>
      </Card>
    </div>
  );
}
