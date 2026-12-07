import { useEffect, useState } from 'react';
import { Maximize2 } from 'lucide-react';
import { api, errorText, svgToDataUrl } from '../../lib/api';
import { useCountdown, useOnline } from '../../lib/hooks';
import type { QrToken } from '../../lib/types';
import { Alert, Card, Loadable, PageHeader, Spinner, Tabs } from '../../components/ui';
import { cx } from '../../lib/style';
import StageSelector from './StageSelector';
import { useConductorDashboard } from './useConductor';

/** FR-8: time-limited dynamic Entry/Exit QR for passengers to scan; refreshed before expiry. */
export default function BusQrPage() {
  const dash = useConductorDashboard();
  const online = useOnline();
  const [kind, setKind] = useState<'entry' | 'exit'>('entry');
  const [qr, setQr] = useState<QrToken | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [big, setBig] = useState(false);
  const left = useCountdown(qr?.expires_at);
  const stageId = dash.data?.bus?.current_stage_id ?? null;

  useEffect(() => {
    if (!online || !stageId) return;
    let active = true;
    api.get<QrToken>(`/api/v1/conductor/bus-qr/${kind}`)
      .then((r) => {
        if (!active) return;
        setQr(r);
        setError(null);
      })
      .catch((err) => active && setError(errorText(err)));
    return () => {
      active = false;
    };
  }, [kind, stageId, tick, online]);

  useEffect(() => {
    if (qr && left <= 5 && online) {
      const id = window.setTimeout(() => setTick((t) => t + 1), 0);
      return () => window.clearTimeout(id);
    }
    return undefined;
  }, [left, qr, online]);

  const qrImage = qr && online && qr.kind === kind && qr.stage_id === stageId && (
    <button type="button" onClick={() => setBig((b) => !b)} className="block w-full" aria-label="Toggle full screen QR" title="Tap to show the QR full screen for passengers">
      <img src={svgToDataUrl(qr.svg)} alt={`${kind} QR code`} className={cx('mx-auto rounded-xl bg-white p-2', big ? 'w-[min(90vw,90vh)]' : 'w-72 max-w-full')} />
    </button>
  );

  return (
    <div className="mx-auto max-w-xl">
      <PageHeader title="Bus Entry / Exit QR" subtitle="Passengers scan this with the TapRide app. It changes every minute and includes the current stage." />
      <Loadable state={dash}>
        {(d) => !d.assigned || !d.route ? (
          <Alert tone="warning">You are not assigned to a bus today.</Alert>
        ) : (
          <Card>
            <StageSelector route={d.route} currentStageId={stageId} onChanged={() => dash.reload()} />
            <div className="mt-4 text-center">
              <Tabs value={kind} onChange={setKind} options={[{ value: 'entry', label: 'Entry QR' }, { value: 'exit', label: 'Exit QR' }]} />
              {!online && <Alert tone="warning">Offline — the QR cannot be refreshed. Passengers cannot be recorded until the connection returns.</Alert>}
              {error && <Alert tone="error">{error}</Alert>}
              {!stageId && <Alert tone="info">Select the current stage to show the QR.</Alert>}
              {online && stageId && !qrImage && !error && <Spinner />}
              {qrImage}
              {qr && online && stageId && (
                <p className="mt-2 text-sm">
                  <b className={kind === 'entry' ? 'text-[#13955a]' : 'text-[#c62828]'}>{kind.toUpperCase()}</b> · {qr.stage_name} · refreshes in {left}s
                </p>
              )}
              <p className="mt-1 flex items-center justify-center gap-1 text-xs text-[#6e7a91]"><Maximize2 className="h-3 w-3" /> Tap the code to enlarge</p>
            </div>
          </Card>
        )}
      </Loadable>
      {big && qrImage && (
        <div className="fixed inset-0 z-[95] flex flex-col items-center justify-center bg-white p-4" onClick={() => setBig(false)}>
          {qrImage}
          <p className="mt-3 text-lg font-extrabold">{kind.toUpperCase()} · {qr?.stage_name} · {left}s</p>
        </div>
      )}
    </div>
  );
}
