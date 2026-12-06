import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api, errorText, svgToDataUrl } from '../../lib/api';
import { useCountdown, useOnline } from '../../lib/hooks';
import type { QrToken } from '../../lib/types';
import { Alert, Button, Card, PageHeader, Spinner } from '../../components/ui';

/**
 * Rolling, single-use wallet QR for conductor-assisted entry/exit (FR-13), used when
 * the passenger cannot scan the bus QR. A new code is fetched before the old one expires.
 */
export default function WalletQrPage() {
  const online = useOnline();
  const [qr, setQr] = useState<QrToken | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const left = useCountdown(qr?.expires_at);

  useEffect(() => {
    if (!online) return;
    let active = true;
    api.post<QrToken>('/api/v1/passenger/wallet-qr')
      .then((r) => {
        if (!active) return;
        setQr(r);
        setError(null);
      })
      .catch((err) => active && setError(errorText(err)));
    return () => {
      active = false;
    };
  }, [tick, online]);

  useEffect(() => {
    if (qr && left <= 3 && online) {
      const id = window.setTimeout(() => setTick((t) => t + 1), 0);
      return () => window.clearTimeout(id);
    }
    return undefined;
  }, [left, qr, online]);

  return (
    <div className="mx-auto max-w-md">
      <PageHeader title="My wallet QR" subtitle="Show this to the conductor if you can’t scan the bus QR. Each code works once and expires in 30 seconds." />
      <Card className="text-center">
        {error && <Alert tone="error" className="mb-3">{error}</Alert>}
        {!online && <Alert tone="warning">You are offline. A wallet QR needs a connection.</Alert>}
        {online && !qr && !error && <Spinner />}
        {qr && online && (
          <>
            <img src={svgToDataUrl(qr.svg)} alt="Wallet QR code" className="mx-auto w-64 max-w-full rounded-xl bg-white p-2" />
            <p className="mt-3 text-sm font-bold">Refreshes in {left}s</p>
          </>
        )}
        <Button variant="secondary" className="mt-3" onClick={() => setTick((t) => t + 1)} disabled={!online}>
          <RefreshCw className="h-4 w-4" /> New code
        </Button>
      </Card>
    </div>
  );
}
