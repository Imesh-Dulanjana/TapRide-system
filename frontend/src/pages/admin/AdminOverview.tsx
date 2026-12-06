import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../lib/api';
import { daysAgoLocal, rs, titleCase, todayLocal } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import { Alert, Card, Field, Input, Loadable, PageHeader, Stat } from '../../components/ui';

interface Oversight {
  date_from: string;
  date_to: string;
  registrations: { in_period: Record<string, number>; total_by_role: Record<string, number> };
  pending_approvals: { owners: number; buses: number };
  transactions: { top_ups: number; top_up_count: number; digital_fares: number; fare_count: number; refunds: number; cash_fares: number; failed_top_ups: number };
  journeys: Record<string, number>;
  exceptions_open: Record<string, number>;
  notifications: Record<string, number>;
  daily: { date: string; digital_fares: number }[];
  generated_at: string;
}

/** FR-30: system oversight across registrations, payments, journeys, exceptions and email. */
export default function AdminOverview() {
  const [from, setFrom] = useState(daysAgoLocal(29));
  const [to, setTo] = useState(todayLocal());
  const state = useApi(() => api.get<Oversight>('/api/v1/admin/oversight', { date_from: from, date_to: to }), [from, to]);

  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <PageHeader title="System oversight" subtitle="Registrations, payments, journeys and exceptions for the selected period." />
      <Card>
        <div className="grid max-w-lg gap-3 sm:grid-cols-2">
          <Field label="From"><Input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></Field>
          <Field label="To"><Input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} /></Field>
        </div>
      </Card>
      <Loadable state={state}>
        {(o) => {
          const openExceptions = Object.values(o.exceptions_open).reduce((a, b) => a + b, 0);
          const failedEmails = (o.notifications.failed ?? 0) + (o.notifications.not_configured ?? 0);
          const max = Math.max(1, ...o.daily.map((d) => d.digital_fares));
          return (
            <>
              {(o.pending_approvals.owners > 0 || o.pending_approvals.buses > 0) && (
                <Alert tone="info">
                  {o.pending_approvals.owners} operator(s) and {o.pending_approvals.buses} bus(es) are waiting for approval. <Link to="/admin/approvals" className="font-bold underline">Review</Link>
                </Alert>
              )}
              {openExceptions > 0 && (
                <Alert tone="warning">{openExceptions} open exception case(s) hold passenger funds. <Link to="/admin/exceptions" className="font-bold underline">Resolve</Link></Alert>
              )}
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <Stat label="Top-ups" value={rs(o.transactions.top_ups, false)} hint={`${o.transactions.top_up_count} successful · ${o.transactions.failed_top_ups} failed`} />
                <Stat label="Digital fares" value={rs(o.transactions.digital_fares, false)} hint={`${o.transactions.fare_count} fares`} tone="green" />
                <Stat label="Cash fares" value={rs(o.transactions.cash_fares, false)} />
                <Stat label="Refunds" value={rs(o.transactions.refunds, false)} />
              </div>
              <div className="grid gap-4 lg:grid-cols-3">
                <Card title="Registrations in period">
                  <ul className="space-y-1 text-sm">
                    {Object.entries(o.registrations.total_by_role).map(([role, total]) => (
                      <li key={role} className="flex justify-between"><span>{titleCase(role)}</span><span><b>{o.registrations.in_period[role] ?? 0}</b> <span className="text-xs text-[#6e7a91]">/ {total} total</span></span></li>
                    ))}
                  </ul>
                </Card>
                <Card title="Journeys">
                  <ul className="space-y-1 text-sm">
                    {Object.keys(o.journeys).length ? Object.entries(o.journeys).map(([k, v]) => (
                      <li key={k} className="flex justify-between"><span>{titleCase(k)}</span><b>{v}</b></li>
                    )) : <li className="text-[#6e7a91]">No journeys in period</li>}
                  </ul>
                </Card>
                <Card title="Email delivery">
                  <ul className="space-y-1 text-sm">
                    {Object.keys(o.notifications).length ? Object.entries(o.notifications).map(([k, v]) => (
                      <li key={k} className="flex justify-between"><span>{titleCase(k)}</span><b>{v}</b></li>
                    )) : <li className="text-[#6e7a91]">No emails in period</li>}
                  </ul>
                  {failedEmails > 0 && <Link to="/admin/notifications" className="mt-2 block text-xs font-bold text-[#2156e8]">View undelivered emails →</Link>}
                </Card>
              </div>
              <Card title="Daily digital fare revenue">
                <div className="flex h-40 items-end gap-1" role="img" aria-label="Daily digital fare revenue chart">
                  {o.daily.map((d) => (
                    <div key={d.date} className="group relative flex-1">
                      <div className="rounded-t bg-[#2156e8]" style={{ height: `${Math.max(2, (d.digital_fares / max) * 150)}px` }} title={`${d.date}: ${rs(d.digital_fares, false)}`} />
                    </div>
                  ))}
                </div>
                <div className="mt-1 flex justify-between text-[10px] text-[#6e7a91]"><span>{o.date_from}</span><span>{o.date_to}</span></div>
              </Card>
            </>
          );
        }}
      </Loadable>
    </div>
  );
}
