import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { CheckCircle2, ExternalLink, XCircle } from 'lucide-react';
import { api, errorText } from '../../lib/api';
import { dateTime, rs } from '../../lib/format';
import { useApi } from '../../lib/hooks';
import type { WalletSnapshot } from '../../lib/types';
import { Alert, Button, Card, Field, Input, PageHeader, Spinner, StatusBadge, Table, Td } from '../../components/ui';

interface Topup {
  reference: string;
  amount: number;
  currency: string;
  status: string;
  checkout_url: string | null;
  failure_reason: string | null;
  created_at: string | null;
  completed_at: string | null;
}

const PRESETS = [500, 1000, 2000, 5000];
const MIN = 200;
const MAX = 50000;

export default function TopUpPage() {
  const wallet = useApi(() => api.get<WalletSnapshot>('/api/v1/passenger/wallet'));
  const history = useApi(() => api.get<{ items: Topup[] }>('/api/v1/passenger/topups'));
  const [amount, setAmount] = useState('1000');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const value = Number(amount);
  const valid = Number.isInteger(value) && value >= MIN && value <= MAX;

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      const topup = await api.post<Topup>('/api/v1/passenger/topups', { amount: value });
      if (!topup.checkout_url) throw new Error('The payment page could not be opened. Please try again.');
      window.location.assign(topup.checkout_url);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <PageHeader title="Top up wallet" subtitle="Pay securely on Stripe’s checkout page (test mode). Your balance changes only after Stripe confirms the payment." />
      <Card>
        {wallet.data && <p className="mb-4 text-sm text-[#6e7a91]">Current balance <b className="text-[#14213d]">{rs(wallet.data.balance)}</b></p>}
        <div className="mb-3 flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button key={p} type="button" onClick={() => setAmount(String(p))} className={`rounded-lg border px-3 py-1.5 text-sm font-bold ${Number(amount) === p ? 'border-[#2156e8] bg-[#eef3ff] text-[#2156e8]' : 'border-[#d9e1ee]'}`}>
              {rs(p, false)}
            </button>
          ))}
        </div>
        <Field label="Amount (LKR)" hint={`Between ${rs(MIN, false)} and ${rs(MAX, false)}, whole rupees.`} error={amount && !valid ? 'Enter a whole amount within the limits.' : null}>
          <Input inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value.replace(/\D/g, ''))} />
        </Field>
        {error && <Alert tone="error" className="mt-3">{error}</Alert>}
        <Button className="mt-4 w-full" size="lg" busy={busy} disabled={!valid} onClick={start}>
          Continue to secure payment <ExternalLink className="h-4 w-4" />
        </Button>
        <p className="mt-2 text-center text-xs text-[#6e7a91]">Card details are entered on Stripe and never reach TapRide.</p>
      </Card>

      <Card title="Recent top-ups">
        {history.loading && !history.data ? <Spinner /> : (
          <Table head={['Date', 'Amount', 'Status']} empty={!history.data?.items.length}>
            {history.data?.items.map((t) => (
              <tr key={t.reference}>
                <Td>{dateTime(t.created_at)}</Td>
                <Td>{rs(t.amount)}</Td>
                <Td>
                  <StatusBadge status={t.status} />
                  {t.status === 'pending' && <Link className="ml-2 text-xs font-bold text-[#2156e8]" to={`/passenger/topup/return?topup=${t.reference}`}>Check status</Link>}
                  {t.failure_reason && <p className="mt-1 text-xs text-[#6e7a91]">{t.failure_reason}</p>}
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}

/** Stripe redirects here. The server asks Stripe for the real status; the URL is never trusted. */
export function TopUpReturnPage() {
  const [params] = useSearchParams();
  const reference = params.get('topup');
  const cancelled = params.get('cancelled') === '1';
  const [result, setResult] = useState<(Topup & { wallet: WalletSnapshot }) | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    if (!reference) return;
    let active = true;
    api
      .post<Topup & { wallet: WalletSnapshot }>(`/api/v1/passenger/topups/${encodeURIComponent(reference)}/confirm`, {}, { cancelled })
      .then((r) => {
        if (!active) return;
        setResult(r);
        setError(null);
        // Card payments normally confirm within seconds; check a few more times.
        if (r.status === 'pending' && !cancelled && attempt < 5) {
          timer.current = window.setTimeout(() => setAttempt((a) => a + 1), 2500);
        }
      })
      .catch((err) => active && setError(errorText(err)));
    return () => {
      active = false;
      window.clearTimeout(timer.current);
    };
  }, [reference, cancelled, attempt]);

  if (!reference) return <Alert tone="error">Missing top-up reference.</Alert>;

  return (
    <div className="mx-auto max-w-md">
      <Card>
        {error && <Alert tone="error">{error} <button type="button" className="font-bold underline" onClick={() => setAttempt((a) => a + 1)}>Check again</button></Alert>}
        {!result && !error && <Spinner label="Confirming payment with Stripe…" />}
        {result && result.status === 'completed' && (
          <div className="text-center">
            <CheckCircle2 className="mx-auto h-12 w-12 text-[#13955a]" />
            <h1 className="mt-2 text-xl font-extrabold">Top-up successful</h1>
            <p className="mt-1 text-sm text-[#6e7a91]">{rs(result.amount)} was added. New balance {rs(result.wallet.balance)}.</p>
          </div>
        )}
        {result && result.status === 'pending' && (
          <Alert tone="info">Stripe has not confirmed this payment yet. Your balance has not changed. <button type="button" className="font-bold underline" onClick={() => setAttempt((a) => a + 1)}>Check again</button></Alert>
        )}
        {result && !['completed', 'pending'].includes(result.status) && (
          <div className="text-center">
            <XCircle className="mx-auto h-12 w-12 text-[#c62828]" />
            <h1 className="mt-2 text-xl font-extrabold">Top-up not completed</h1>
            <p className="mt-1 text-sm text-[#6e7a91]">{result.failure_reason ?? `Status: ${result.status}`}. Your balance was not changed.</p>
          </div>
        )}
        <div className="mt-5 flex gap-2">
          <Link to="/passenger" className="flex-1"><Button variant="secondary" className="w-full">Home</Button></Link>
          <Link to="/passenger/topup" className="flex-1"><Button className="w-full">Top-ups</Button></Link>
        </div>
      </Card>
    </div>
  );
}
