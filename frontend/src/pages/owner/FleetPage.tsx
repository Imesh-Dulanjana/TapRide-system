import { useState } from 'react';
import { Plus, Printer, RefreshCw } from 'lucide-react';
import { api, errorText, fetchSvgDataUrl } from '../../lib/api';
import { useAuth } from '../../lib/auth';
import { dateOnly } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import { Alert, Button, Card, Field, Input, Loadable, Modal, PageHeader, Select, StatusBadge, Table, Td } from '../../components/ui';

export interface OwnerBus {
  id: number;
  plate_number: string;
  chassis_number: string;
  seat_capacity: number;
  status: string;
  review_note: string | null;
  route: { id: number; route_code: string; name: string } | null;
  crew: { assignment_id: number; crew_id: number; name: string; role: string; assigned_from: string; assigned_to: string | null; shift: string | null }[];
  created_at: string;
}

interface RouteOption { id: number; route_code: string; name: string }

export default function FleetPage() {
  const { user } = useAuth();
  const approved = user?.owner?.status === 'approved';
  const buses = useApi(() => api.get<{ items: OwnerBus[] }>('/api/v1/owner/buses'));
  const routes = useApi(() => api.get<{ items: RouteOption[] }>('/api/v1/owner/routes'));
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<OwnerBus | null>(null);
  const [qrBus, setQrBus] = useState<OwnerBus | null>(null);

  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <PageHeader
        title="Fleet"
        subtitle="Register buses for administrator approval, set routes and print the static QR codes."
        actions={<Button disabled={!approved} onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Register bus</Button>}
      />
      {!approved && <Alert tone="warning">Your operator account must be approved by an administrator before you can register buses.</Alert>}
      <Card>
        <Loadable state={buses}>
          {(d) => (
            <Table head={['Plate', 'Route', 'Seats', 'Status', 'Crew', '']} empty={!d.items.length}>
              {d.items.map((b) => (
                <tr key={b.id}>
                  <Td><b>{b.plate_number}</b><br /><span className="text-xs text-[#6e7a91]">{b.chassis_number}</span></Td>
                  <Td>{b.route ? `${b.route.route_code} · ${b.route.name}` : '—'}</Td>
                  <Td>{b.seat_capacity}</Td>
                  <Td><StatusBadge status={b.status} />{b.review_note && <p className="mt-1 max-w-[220px] text-xs text-[#6e7a91]">{b.review_note}</p>}</Td>
                  <Td>
                    {b.crew.length ? b.crew.map((c) => (
                      <p key={c.assignment_id} className="text-xs">{c.name} <span className="text-[#6e7a91]">({c.role}{c.shift ? `, ${c.shift}` : ''})</span></p>
                    )) : <span className="text-xs text-[#6e7a91]">No crew</span>}
                  </Td>
                  <Td className="whitespace-nowrap text-right">
                    <Button size="sm" variant="secondary" disabled={!approved} onClick={() => setEditing(b)}>Edit</Button>{' '}
                    <Button size="sm" variant="secondary" disabled={b.status !== 'active'} onClick={() => setQrBus(b)}>QR codes</Button>
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Loadable>
      </Card>
      {adding && <BusForm routes={routes.data?.items ?? []} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); buses.reload(); }} />}
      {editing && <BusForm bus={editing} routes={routes.data?.items ?? []} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); buses.reload(); }} />}
      {qrBus && <StaticQrModal bus={qrBus} onClose={() => setQrBus(null)} />}
    </div>
  );
}

function BusForm({ bus, routes, onClose, onSaved }: { bus?: OwnerBus; routes: RouteOption[]; onClose: () => void; onSaved: () => void }) {
  const [plate, setPlate] = useState(bus?.plate_number ?? '');
  const [chassis, setChassis] = useState(bus?.chassis_number ?? '');
  const [routeId, setRouteId] = useState<number | ''>(bus?.route?.id ?? '');
  const [seats, setSeats] = useState(String(bus?.seat_capacity ?? 50));
  const [active, setActive] = useState(bus ? bus.status !== 'inactive' : true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      if (bus) {
        const body: Record<string, unknown> = { route_id: routeId || null, seat_capacity: Number(seats) };
        if (bus.status === 'active' || bus.status === 'inactive') body.active = active;
        await api.patch(`/api/v1/owner/buses/${bus.id}`, body);
      } else {
        await api.post('/api/v1/owner/buses', { plate_number: plate.trim(), chassis_number: chassis.trim(), route_id: routeId, seat_capacity: Number(seats) });
      }
      onSaved();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open title={bus ? `Edit ${bus.plate_number}` : 'Register a bus'} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} disabled={!routeId || (!bus && (!plate || !chassis))} onClick={save}>Save</Button></>}>
      <div className="space-y-3">
        {!bus && <Alert tone="info">New buses are reviewed by an administrator before they can carry TapRide passengers.</Alert>}
        <Alert tone="error">{error}</Alert>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Plate number"><Input disabled={Boolean(bus)} value={plate} onChange={(e) => setPlate(e.target.value.toUpperCase())} placeholder="NB-1234" /></Field>
          <Field label="Chassis number"><Input disabled={Boolean(bus)} value={chassis} onChange={(e) => setChassis(e.target.value.toUpperCase())} /></Field>
          <Field label="Route">
            <Select value={routeId} onChange={(e) => setRouteId(e.target.value ? Number(e.target.value) : '')}>
              <option value="">Select route…</option>
              {routes.map((r) => <option key={r.id} value={r.id}>{r.route_code} · {r.name}</option>)}
            </Select>
          </Field>
          <Field label="Seat capacity"><Input inputMode="numeric" value={seats} onChange={(e) => setSeats(e.target.value.replace(/\D/g, ''))} /></Field>
        </div>
        {bus && (bus.status === 'active' || bus.status === 'inactive') && (
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> In service</label>
        )}
      </div>
    </Modal>
  );
}

function StaticQrModal({ bus, onClose }: { bus: OwnerBus; onClose: () => void }) {
  const [version, setVersion] = useState(0);
  const codes = useApi(async () => ({
    entry: await fetchSvgDataUrl(`/api/v1/owner/buses/${bus.id}/static-qr/entry.svg`),
    exit: await fetchSvgDataUrl(`/api/v1/owner/buses/${bus.id}/static-qr/exit.svg`),
  }), [bus.id, version]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const regenerate = async () => {
    if (!window.confirm('Replace the printed QR codes? Previously printed codes for this bus will stop working.')) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(`/api/v1/owner/buses/${bus.id}/static-qr/regenerate`);
      setVersion((v) => v + 1);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open wide title={`Printed QR codes · ${bus.plate_number}`} onClose={onClose}
      footer={<>
        <Button variant="secondary" busy={busy} onClick={regenerate}><RefreshCw className="h-4 w-4" /> Replace codes</Button>
        <Button onClick={() => window.print()}><Printer className="h-4 w-4" /> Print</Button>
      </>}>
      <p className="mb-3 text-sm text-[#6e7a91] print:hidden">Display these inside the bus as a fallback when the conductor’s device can’t show the dynamic QR. Passengers choose their stage after scanning. Generated {dateOnly(new Date().toISOString())}.</p>
      <Alert tone="error">{error}</Alert>
      <Loadable state={codes}>
        {(c) => (
          <div className="grid gap-4 sm:grid-cols-2">
            {(['entry', 'exit'] as const).map((k) => (
              <div key={k} className="rounded-2xl border-2 border-[#14213d] p-4 text-center">
                <p className={`text-2xl font-extrabold ${k === 'entry' ? 'text-[#13955a]' : 'text-[#c62828]'}`}>{k === 'entry' ? 'ENTRY' : 'EXIT'}</p>
                <img src={c[k]} alt={`${k} QR for ${bus.plate_number}`} className="mx-auto my-2 w-56" />
                <p className="text-sm font-bold">TapRide · {bus.plate_number}</p>
                <p className="text-xs">{bus.route?.route_code} {bus.route?.name}</p>
              </div>
            ))}
          </div>
        )}
      </Loadable>
    </Modal>
  );
}
