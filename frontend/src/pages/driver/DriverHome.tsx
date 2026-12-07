import { api } from '../../lib/api';
import { dateOnly } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import type { RouteInfo } from '../../lib/types';
import { Alert, Card, Loadable, PageHeader, Table, Td } from '../../components/ui';

interface DriverDashboard {
  license_number: string | null;
  current: {
    bus: { id: number; plate_number: string; seat_capacity: number; current_stage_id: number | null };
    route: RouteInfo | null;
    conductor: { name: string; shift: string | null } | null;
    shift: string | null;
    assigned_from: string;
    assigned_to: string | null;
  } | null;
  upcoming: { bus: string; route: string | null; assigned_from: string; assigned_to: string | null; shift: string | null }[];
}

export default function DriverHome() {
  const state = useApi(() => api.get<DriverDashboard>('/api/v1/driver/dashboard'));
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <PageHeader title="Driver dashboard" subtitle="Your bus, route and shift assignments" />
      <Loadable state={state}>
        {(d) => (
          <>
            {d.current ? (
              <Card title={`Today: bus ${d.current.bus.plate_number}`} subtitle={d.current.shift ? `Shift ${d.current.shift}` : undefined}>
                <dl className="grid gap-3 text-sm sm:grid-cols-3">
                  <div><dt className="text-xs text-[#6e7a91]">Route</dt><dd className="font-bold">{d.current.route ? `${d.current.route.route_code} · ${d.current.route.name}` : '—'}</dd></div>
                  <div><dt className="text-xs text-[#6e7a91]">Conductor</dt><dd className="font-bold">{d.current.conductor?.name ?? '—'}</dd></div>
                  <div><dt className="text-xs text-[#6e7a91]">Licence</dt><dd className="font-bold">{d.license_number ?? '—'}</dd></div>
                </dl>
                {d.current.route && (
                  <ol className="mt-4 flex flex-wrap gap-2 text-xs">
                    {d.current.route.stages.filter((s) => s.is_active).map((s) => (
                      <li key={s.id} className={`rounded-full px-2.5 py-1 font-bold ${s.id === d.current?.bus.current_stage_id ? 'bg-[#2156e8] text-white' : 'bg-[#eef2f8] text-[#3c4860]'}`}>
                        {s.stage_order}. {s.name}
                      </li>
                    ))}
                  </ol>
                )}
              </Card>
            ) : <Alert tone="warning">You have no bus assignment today.</Alert>}
            <Card title="Assignments">
              <Table head={['Bus', 'Route', 'From', 'To', 'Shift']} empty={!d.upcoming.length}>
                {d.upcoming.map((a, i) => (
                  <tr key={i}><Td>{a.bus}</Td><Td>{a.route ?? '—'}</Td><Td>{dateOnly(a.assigned_from)}</Td><Td>{a.assigned_to ? dateOnly(a.assigned_to) : 'Ongoing'}</Td><Td>{a.shift ?? '—'}</Td></tr>
                ))}
              </Table>
            </Card>
          </>
        )}
      </Loadable>
    </div>
  );
}
