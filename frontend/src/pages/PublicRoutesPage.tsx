import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../lib/api';
import { useAuth } from '../lib/auth';
import { rs } from '../lib/format';
import { useApi } from '../lib/hooks';
import { ROLE_HOME, type RouteInfo } from '../lib/types';
import ConnectionBanner from '../components/ConnectionBanner';
import { Card, Empty, Field, Loadable, PageHeader, Select } from '../components/ui';

/** Fare transparency: published routes, stages and current stage-to-stage fares. */
export default function PublicRoutesPage() {
  const { user } = useAuth();
  const routes = useApi(() => api.get<{ items: RouteInfo[] }>('/api/v1/routes'));
  const [routeId, setRouteId] = useState<number | ''>('');
  const current = routeId || routes.data?.items[0]?.id || null;
  const detail = useApi(() => (current ? api.get<RouteInfo>(`/api/v1/routes/${current}`) : Promise.resolve(null as unknown as RouteInfo)), [current]);
  const [from, setFrom] = useState<number | ''>('');
  const [to, setTo] = useState<number | ''>('');

  const stages = (detail.data?.stages ?? []).filter((s) => s.is_active).sort((a, b) => a.stage_order - b.stage_order);
  const fare = detail.data?.fares?.find((f) => f.entry_stage_id === from && f.exit_stage_id === to)?.fare;

  return (
    <div className="min-h-screen bg-[#f5f8fd]">
      <ConnectionBanner />
      <header className="border-b border-[#e4eaf3] bg-white">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4">
          <Link to="/" className="flex items-center gap-2 font-['Manrope',sans-serif] text-lg font-extrabold"><img src="/logo.jpeg" alt="" className="h-7 w-7 rounded-lg" /> TapRide</Link>
          <Link to={user ? ROLE_HOME[user.role] : '/login'} className="text-sm font-bold text-[#2156e8]">{user ? 'My dashboard' : 'Sign in'}</Link>
        </div>
      </header>
      <main className="mx-auto max-w-5xl space-y-4 px-4 py-6">
        <PageHeader title="Routes & fares" subtitle="Current fares between stages. When you board, the highest fare on the route is held and only your actual fare is charged when you get off." />
        <Loadable state={routes}>
          {(d) => d.items.length === 0 ? <Empty title="No routes are published yet" /> : (
            <>
              <Card>
                <div className="grid gap-3 sm:grid-cols-3">
                  <Field label="Route">
                    <Select value={current ?? ''} onChange={(e) => { setRouteId(Number(e.target.value)); setFrom(''); setTo(''); }}>
                      {d.items.map((r) => <option key={r.id} value={r.id}>{r.route_code} · {r.name}</option>)}
                    </Select>
                  </Field>
                  <Field label="From">
                    <Select value={from} onChange={(e) => setFrom(e.target.value ? Number(e.target.value) : '')}>
                      <option value="">Select…</option>
                      {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                    </Select>
                  </Field>
                  <Field label="To">
                    <Select value={to} onChange={(e) => setTo(e.target.value ? Number(e.target.value) : '')}>
                      <option value="">Select…</option>
                      {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                    </Select>
                  </Field>
                </div>
                {from && to && from !== to && (
                  <p className="mt-4 text-lg">Fare: <b>{fare !== undefined ? rs(fare, false) : 'not published for this pair'}</b></p>
                )}
              </Card>
              {detail.data && (
                <Card title={`${detail.data.route_code} · ${detail.data.name}`} subtitle={`Maximum fare held when boarding: ${rs(detail.data.max_fare, false)}`}>
                  <ol className="flex flex-wrap gap-2 text-xs">
                    {stages.map((s) => <li key={s.id} className="rounded-full bg-[#eef2f8] px-2.5 py-1 font-bold">{s.stage_order}. {s.name}{s.distance_from_origin_km !== null && ` · ${s.distance_from_origin_km} km`}</li>)}
                  </ol>
                </Card>
              )}
            </>
          )}
        </Loadable>
      </main>
    </div>
  );
}
