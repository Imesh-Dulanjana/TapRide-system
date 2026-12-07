import { Link } from 'react-router-dom';
import { AlertTriangle, Bus, QrCode, ScanLine, Wallet } from 'lucide-react';
import { api } from '../../lib/api';
import { useAuth } from '../../lib/auth';
import { dateTime, rs } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import type { JourneyPayload, WalletSnapshot } from '../../lib/types';
import { Alert, Button, Card, Loadable } from '../../components/ui';

interface Active {
  journey: JourneyPayload | null;
  under_review: JourneyPayload[];
}

export default function PassengerHome() {
  const { user } = useAuth();
  const wallet = useApi(() => api.get<WalletSnapshot>('/api/v1/passenger/wallet'));
  const active = useApi(() => api.get<Active>('/api/v1/passenger/journeys/active'));

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <p className="text-sm text-[#6e7a91]">Hello, <b className="text-[#14213d]">{user?.full_name}</b></p>

      <Loadable state={wallet} label="Loading wallet…">
        {(w) => (
          <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-[#2F6BF3] via-[#1F55E6] to-[#123BB8] p-6 text-white shadow-[0_18px_40px_rgba(29,80,224,0.24)]">
            <div aria-hidden className="absolute -right-12 -top-16 h-52 w-52 rounded-full bg-white/10" />
            <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-blue-100">Available balance</p>
            <p className="mt-2 font-['Manrope',sans-serif] text-4xl font-extrabold">{rs(w.available_balance)}</p>
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-blue-100">
              <span>Wallet balance {rs(w.balance)}</span>
              {w.held_balance > 0 && <span>On hold {rs(w.held_balance)}</span>}
            </div>
            {w.status !== 'active' && <p className="mt-2 text-xs font-bold text-amber-200">Wallet is {w.status}.</p>}
            <div className="relative mt-5 flex flex-wrap gap-2">
              <Link to="/passenger/topup" className="inline-flex items-center gap-2 rounded-lg bg-white px-4 py-2 text-sm font-bold text-[#1f4fd6]">
                <Wallet className="h-4 w-4" /> Top up
              </Link>
              <Link to="/passenger/wallet-qr" className="inline-flex items-center gap-2 rounded-lg border border-white/40 px-4 py-2 text-sm font-bold">
                <QrCode className="h-4 w-4" /> My wallet QR
              </Link>
            </div>
          </section>
        )}
      </Loadable>

      <Loadable state={active} label="Checking for an open journey…">
        {(a) => (
          <>
            {a.journey ? (
              <Card title="Journey in progress" subtitle="Scan the Exit QR when you get off.">
                <div className="flex items-start gap-3">
                  <span className="grid h-11 w-11 place-items-center rounded-xl bg-[#eaf0ff] text-[#275ce0]"><Bus className="h-5 w-5" /></span>
                  <div className="text-sm">
                    <p className="font-bold">{a.journey.route.route_code} · {a.journey.route.name}</p>
                    <p className="text-[#6e7a91]">Boarded at {a.journey.entry_stage.name} · {dateTime(a.journey.entry_time)}</p>
                    <p className="text-[#6e7a91]">Bus {a.journey.bus?.plate_number} · Maximum fare held {rs(a.journey.hold_amount)}</p>
                  </div>
                </div>
                <Link to="/passenger/scan" className="mt-4 inline-flex">
                  <Button><ScanLine className="h-4 w-4" /> Scan Exit QR</Button>
                </Link>
              </Card>
            ) : (
              <Card title="Ready to ride" subtitle="Scan the Entry QR shown by the conductor when you board.">
                <Link to="/passenger/scan"><Button size="lg"><ScanLine className="h-5 w-5" /> Scan to board</Button></Link>
              </Card>
            )}
            {a.under_review.map((j) => (
              <Alert key={j.id} tone="warning">
                <span className="flex items-center gap-1 font-bold"><AlertTriangle className="h-4 w-4" /> Journey under review</span>
                {j.route.route_code} from {j.entry_stage.name} ({dateTime(j.entry_time)}): {j.exception_reason ?? 'The journey was not closed normally.'}{' '}
                {rs(j.hold_amount)} stays on hold until an administrator reviews it. No fare is charged automatically.
              </Alert>
            ))}
          </>
        )}
      </Loadable>

      <div className="grid gap-3 sm:grid-cols-2">
        <Link to="/passenger/history" className="rounded-2xl border border-[#e4eaf3] bg-white p-4 text-sm font-bold hover:border-[#2156e8]">Transactions & receipts →</Link>
        <Link to="/routes" className="rounded-2xl border border-[#e4eaf3] bg-white p-4 text-sm font-bold hover:border-[#2156e8]">Routes & fare table →</Link>
      </div>
    </div>
  );
}
