import { useMemo, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { api, errorText } from '../../lib/api';
import { dateTime, rs } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import type { RouteInfo, Stage } from '../../lib/types';
import { Alert, Button, Card, Empty, Field, Input, Loadable, Modal, PageHeader, StatusBadge, Table, Tabs, Td } from '../../components/ui';

/** FR-28 / UC-08: routes, stages and the stage-to-stage fare table (versioned on the server). */
export default function RoutesPage() {
  const routes = useApi(() => api.get<{ items: RouteInfo[] }>('/api/v1/admin/routes'));
  const [selected, setSelected] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const current = selected ?? routes.data?.items[0]?.id ?? null;

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader title="Routes & fares" subtitle="Fare changes apply to new journeys only; past journeys keep the fare they were charged." actions={<Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" /> New route</Button>} />
      <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
        <Card className="h-fit p-3">
          <Loadable state={routes}>
            {(d) => d.items.length ? (
              <ul className="space-y-1">
                {d.items.map((r) => (
                  <li key={r.id}>
                    <button type="button" onClick={() => setSelected(r.id)} className={`w-full rounded-lg px-3 py-2 text-left text-sm ${current === r.id ? 'bg-[#eef3ff] text-[#2156e8]' : 'hover:bg-[#f5f8fd]'}`}>
                      <b>{r.route_code}</b> {r.status !== 'active' && <StatusBadge status={r.status} />}<br />
                      <span className="text-xs text-[#6e7a91]">{r.name}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : <Empty title="No routes yet" />}
          </Loadable>
        </Card>
        {current ? <RouteEditor key={current} routeId={current} onChanged={routes.reload} /> : <Card><Empty title="Create a route to get started" /></Card>}
      </div>
      {creating && <RouteForm onClose={() => setCreating(false)} onSaved={(r) => { setCreating(false); routes.reload(); setSelected(r.id); }} />}
    </div>
  );
}

function RouteForm({ route, onClose, onSaved }: { route?: RouteInfo; onClose: () => void; onSaved: (r: RouteInfo) => void }) {
  const [form, setForm] = useState({
    route_code: route?.route_code ?? '', name: route?.name ?? '', origin: route?.origin ?? '', destination: route?.destination ?? '',
    distance_km: route?.distance_km ? String(route.distance_km) : '', max_fare_override: route?.max_fare_override ? String(route.max_fare_override) : '',
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const save = async () => {
    setBusy(true);
    setError(null);
    const base = { name: form.name.trim(), origin: form.origin.trim() || null, destination: form.destination.trim() || null, distance_km: form.distance_km ? Number(form.distance_km) : null };
    try {
      const r = route
        ? await api.patch<RouteInfo>(`/api/v1/admin/routes/${route.id}`, { ...base, max_fare_override: form.max_fare_override ? Number(form.max_fare_override) : 0 })
        : await api.post<RouteInfo>('/api/v1/admin/routes', { ...base, route_code: form.route_code.trim() });
      onSaved(r);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title={route ? `Edit ${route.route_code}` : 'New route'} onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} disabled={!form.name || (!route && !form.route_code)} onClick={save}>Save</Button></>}>
      <div className="space-y-3">
        <Alert tone="error">{error}</Alert>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Route code"><Input disabled={Boolean(route)} value={form.route_code} onChange={set('route_code')} placeholder="e.g. 48" /></Field>
          <Field label="Name"><Input value={form.name} onChange={set('name')} placeholder="Origin - Destination" /></Field>
          <Field label="Origin"><Input value={form.origin} onChange={set('origin')} /></Field>
          <Field label="Destination"><Input value={form.destination} onChange={set('destination')} /></Field>
          <Field label="Distance (km)"><Input inputMode="decimal" value={form.distance_km} onChange={set('distance_km')} /></Field>
          {route && (
            <Field label="Maximum hold override (Rs.)" hint="Blank = highest fare in the table">
              <Input inputMode="numeric" value={form.max_fare_override} onChange={(e) => setForm((f) => ({ ...f, max_fare_override: e.target.value.replace(/\D/g, '') }))} />
            </Field>
          )}
        </div>
      </div>
    </Modal>
  );
}

function RouteEditor({ routeId, onChanged }: { routeId: number; onChanged: () => void }) {
  const state = useApi(() => api.get<RouteInfo>(`/api/v1/admin/routes/${routeId}`), [routeId]);
  const [tab, setTab] = useState<'fares' | 'stages' | 'history'>('fares');
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const apply = (r: RouteInfo) => {
    state.setData(r);
    onChanged();
  };
  const toggleStatus = async (r: RouteInfo) => {
    setError(null);
    try {
      apply(await api.patch<RouteInfo>(`/api/v1/admin/routes/${r.id}`, { status: r.status === 'active' ? 'inactive' : 'active' }));
      state.reload();
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <Loadable state={state}>
      {(r) => (
        <Card
          title={`${r.route_code} · ${r.name}`}
          subtitle={<>Maximum fare hold: <b>{rs(r.max_fare, false)}</b>{r.max_fare_override ? ' (override)' : ' (highest fare)'} · <StatusBadge status={r.status} /></>}
          actions={<><Button size="sm" variant="secondary" onClick={() => setEditing(true)}>Edit route</Button><Button size="sm" variant={r.status === 'active' ? 'danger' : 'success'} onClick={() => toggleStatus(r)}>{r.status === 'active' ? 'Deactivate' : 'Activate'}</Button></>}
        >
          <Alert tone="error" onClose={() => setError(null)}>{error}</Alert>
          <Tabs value={tab} onChange={setTab} options={[{ value: 'fares', label: 'Fare table' }, { value: 'stages', label: 'Stages' }, { value: 'history', label: 'Fare history' }]} />
          {tab === 'fares' && <FareMatrix route={r} onSaved={apply} />}
          {tab === 'stages' && <StageList route={r} onSaved={apply} />}
          {tab === 'history' && <FareHistory route={r} />}
          {editing && <RouteForm route={r} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); state.reload(); onChanged(); }} />}
        </Card>
      )}
    </Loadable>
  );
}

function FareMatrix({ route, onSaved }: { route: RouteInfo; onSaved: (r: RouteInfo) => void }) {
  const stages = useMemo(() => route.stages.filter((s) => s.is_active).sort((a, b) => a.stage_order - b.stage_order), [route.stages]);
  const fareMap = useMemo(() => {
    const m = new Map<string, number>();
    route.fares?.forEach((f) => m.set(`${f.entry_stage_id}-${f.exit_stage_id}`, f.fare));
    return m;
  }, [route.fares]);
  const [edit, setEdit] = useState<{ a: Stage; b: Stage } | null>(null);

  if (stages.length < 2) return <Empty title="Add at least two stages to set fares." />;
  return (
    <>
      <p className="mb-2 text-xs text-[#6e7a91]">Rows: boarding stage. Columns: exit stage. Click a cell to set or change a fare. Missing fares (—) send the journey to administrator review.</p>
      <div className="overflow-auto rounded-xl border border-[#e4eaf3]">
        <table className="text-xs">
          <thead>
            <tr className="bg-[#f5f8fd]">
              <th className="sticky left-0 bg-[#f5f8fd] px-2 py-2 text-left">From \ To</th>
              {stages.map((s) => <th key={s.id} className="min-w-[72px] px-2 py-2 font-bold" title={s.name}>{s.stage_order}. {s.name.slice(0, 12)}</th>)}
            </tr>
          </thead>
          <tbody>
            {stages.map((a) => (
              <tr key={a.id} className="border-t border-[#eef2f7]">
                <th className="sticky left-0 bg-white px-2 py-1.5 text-left font-bold">{a.stage_order}. {a.name}</th>
                {stages.map((b) => {
                  const v = fareMap.get(`${a.id}-${b.id}`);
                  return (
                    <td key={b.id} className="px-1 py-1 text-center">
                      {a.id === b.id ? <span className="text-[#c5cddb]">·</span> : (
                        <button type="button" onClick={() => setEdit({ a, b })} className={`w-full rounded px-1.5 py-1 hover:bg-[#eef3ff] ${v === undefined ? 'text-[#c62828]' : ''}`}>
                          {v ?? '—'}
                        </button>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {edit && <FareModal route={route} a={edit.a} b={edit.b} current={fareMap.get(`${edit.a.id}-${edit.b.id}`)} reverse={fareMap.get(`${edit.b.id}-${edit.a.id}`)} onClose={() => setEdit(null)} onSaved={(r) => { setEdit(null); onSaved(r); }} />}
    </>
  );
}

function FareModal({ route, a, b, current, reverse, onClose, onSaved }: {
  route: RouteInfo; a: Stage; b: Stage; current?: number; reverse?: number; onClose: () => void; onSaved: (r: RouteInfo) => void;
}) {
  const [fare, setFare] = useState(current ? String(current) : '');
  const [both, setBoth] = useState(current === undefined || current === reverse);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (remove: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const body = { entry_stage_id: a.id, exit_stage_id: b.id, both_directions: both };
      onSaved(remove
        ? await api.post<RouteInfo>(`/api/v1/admin/routes/${route.id}/fares/remove`, body)
        : await api.put<RouteInfo>(`/api/v1/admin/routes/${route.id}/fares`, { ...body, fare: Number(fare) }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title={`${a.name} → ${b.name}`} onClose={onClose}
      footer={<>
        {current !== undefined && <Button variant="danger" busy={busy} onClick={() => window.confirm('Remove this fare? Journeys on this stage pair will go to review.') && run(true)}><Trash2 className="h-4 w-4" /> Remove</Button>}
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button busy={busy} disabled={!(Number(fare) > 0)} onClick={() => run(false)}>Save fare</Button>
      </>}>
      <div className="space-y-3">
        <Alert tone="error">{error}</Alert>
        <Field label="Fare (Rs.)" hint={current !== undefined ? `Current: ${rs(current, false)}. The new fare applies to journeys that start after saving.` : 'No fare set yet.'}>
          <Input inputMode="numeric" value={fare} onChange={(e) => setFare(e.target.value.replace(/\D/g, ''))} autoFocus />
        </Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={both} onChange={(e) => setBoth(e.target.checked)} /> Same fare for {b.name} → {a.name}{reverse !== undefined && ` (currently ${rs(reverse, false)})`}</label>
      </div>
    </Modal>
  );
}

function StageList({ route, onSaved }: { route: RouteInfo; onSaved: (r: RouteInfo) => void }) {
  const stages = [...route.stages].sort((a, b) => a.stage_order - b.stage_order);
  const [name, setName] = useState('');
  const [km, setKm] = useState('');
  const [position, setPosition] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const call = async (fn: () => Promise<RouteInfo>) => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await fn());
      return true;
    } catch (err) {
      setError(errorText(err));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const add = async () => {
    const ok = await call(() => api.post<RouteInfo>(`/api/v1/admin/routes/${route.id}/stages`, {
      name: name.trim(), distance_from_origin_km: km ? Number(km) : null, position: position ? Number(position) : null,
    }));
    if (ok) {
      setName('');
      setKm('');
      setPosition('');
    }
  };

  const rename = (s: Stage) => {
    const value = window.prompt('Stage name', s.name);
    if (value && value.trim() && value.trim() !== s.name) void call(() => api.patch<RouteInfo>(`/api/v1/admin/routes/${route.id}/stages/${s.id}`, { name: value.trim() }));
  };

  return (
    <div className="space-y-3">
      <Alert tone="error" onClose={() => setError(null)}>{error}</Alert>
      <Table head={['#', 'Stage', 'Km from origin', 'Status', '']} empty={!stages.length}>
        {stages.map((s) => (
          <tr key={s.id}>
            <Td>{s.stage_order}</Td>
            <Td><b>{s.name}</b></Td>
            <Td>{s.distance_from_origin_km ?? '—'}</Td>
            <Td><StatusBadge status={s.is_active ? 'active' : 'inactive'} /></Td>
            <Td className="whitespace-nowrap text-right">
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => rename(s)}>Rename</Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => call(() => api.patch<RouteInfo>(`/api/v1/admin/routes/${route.id}/stages/${s.id}`, { is_active: !s.is_active }))}>{s.is_active ? 'Deactivate' : 'Activate'}</Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => window.confirm(`Delete stage ${s.name}? Only stages without fares or history can be deleted.`) && call(() => api.delete<RouteInfo>(`/api/v1/admin/routes/${route.id}/stages/${s.id}`))}>Delete</Button>
            </Td>
          </tr>
        ))}
      </Table>
      <div className="grid gap-2 rounded-xl bg-[#f5f8fd] p-3 sm:grid-cols-[1fr_120px_100px_auto] sm:items-end">
        <Field label="New stage name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Km"><Input inputMode="decimal" value={km} onChange={(e) => setKm(e.target.value)} /></Field>
        <Field label="Position"><Input inputMode="numeric" placeholder="end" value={position} onChange={(e) => setPosition(e.target.value.replace(/\D/g, ''))} /></Field>
        <Button busy={busy} disabled={!name.trim()} onClick={add}>Add stage</Button>
      </div>
    </div>
  );
}

function FareHistory({ route }: { route: RouteInfo }) {
  const state = useApi(() => api.get<{ items: { id: number; entry_stage_id: number; exit_stage_id: number; fare: number; effective_from: string; effective_to: string | null }[] }>(`/api/v1/admin/routes/${route.id}/fare-history`), [route.id, route.fares?.length]);
  const name = (id: number) => route.stages.find((s) => s.id === id)?.name ?? `#${id}`;
  return (
    <Loadable state={state}>
      {(d) => (
        <Table head={['From', 'To', 'Fare', 'Effective from', 'Until']} empty={!d.items.length}>
          {d.items.slice(0, 200).map((f) => (
            <tr key={f.id}>
              <Td>{name(f.entry_stage_id)}</Td><Td>{name(f.exit_stage_id)}</Td><Td>{rs(f.fare, false)}</Td>
              <Td>{dateTime(f.effective_from)}</Td><Td>{f.effective_to ? dateTime(f.effective_to) : <b>current</b>}</Td>
            </tr>
          ))}
        </Table>
      )}
    </Loadable>
  );
}
