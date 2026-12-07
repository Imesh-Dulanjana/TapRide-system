import { useState } from 'react';
import { api } from '../../lib/api';
import { daysAgoLocal, dateTime, rs, titleCase, todayLocal } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import type { Paged } from '../../lib/types';
import { Button, Card, Field, Input, Loadable, PageHeader, Select, Table, Td } from '../../components/ui';

interface Tx {
  id: number; reference: string; wallet_id: number; journey_id: number | null; type: string;
  amount: number; balance_after: number; description: string | null; created_at: string;
}

const TYPES = ['topup', 'fare', 'hold', 'hold_release', 'refund', 'adjustment'];

/** FR-30: wallet ledger across all passengers (append-only). */
export default function TransactionsPage() {
  const [type, setType] = useState('');
  const [from, setFrom] = useState(daysAgoLocal(6));
  const [to, setTo] = useState(todayLocal());
  const [page, setPage] = useState(1);
  const state = useApi(() => api.get<Paged<Tx>>('/api/v1/admin/transactions', { type: type || null, date_from: from, date_to: to, page, page_size: 50 }), [type, from, to, page]);

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader title="Wallet transactions" subtitle="Every balance change is recorded here and cannot be edited." />
      <Card>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Type">
            <Select value={type} onChange={(e) => { setType(e.target.value); setPage(1); }}>
              <option value="">All types</option>
              {TYPES.map((t) => <option key={t} value={t}>{titleCase(t)}</option>)}
            </Select>
          </Field>
          <Field label="From"><Input type="date" value={from} max={to} onChange={(e) => { setFrom(e.target.value); setPage(1); }} /></Field>
          <Field label="To"><Input type="date" value={to} min={from} onChange={(e) => { setTo(e.target.value); setPage(1); }} /></Field>
        </div>
      </Card>
      <Card>
        <Loadable state={state}>
          {(d) => (
            <>
              <Table head={['Time', 'Type', 'Wallet', 'Journey', 'Amount', 'Balance after', 'Description']} empty={!d.items.length}>
                {d.items.map((t) => (
                  <tr key={t.id}>
                    <Td className="whitespace-nowrap">{dateTime(t.created_at)}</Td>
                    <Td>{titleCase(t.type)}</Td>
                    <Td>#{t.wallet_id}</Td>
                    <Td>{t.journey_id ? `#${t.journey_id}` : '—'}</Td>
                    <Td><b>{rs(t.amount)}</b></Td>
                    <Td>{rs(t.balance_after)}</Td>
                    <Td className="text-xs">{t.description ?? '—'}</Td>
                  </tr>
                ))}
              </Table>
              <div className="mt-3 flex justify-end gap-2">
                <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                <Button size="sm" variant="secondary" disabled={!d.has_more} onClick={() => setPage((p) => p + 1)}>Next</Button>
              </div>
            </>
          )}
        </Loadable>
      </Card>
    </div>
  );
}
