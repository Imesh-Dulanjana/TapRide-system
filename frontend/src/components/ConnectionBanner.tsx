import { WifiOff } from 'lucide-react';
import { useOnline } from '../lib/hooks';

/**
 * Shown on every screen while the device is offline. TapRide is online-only:
 * scans, payments and tickets need a live connection and are never queued.
 */
export default function ConnectionBanner() {
  const online = useOnline();
  if (online) return null;
  return (
    <div role="alert" className="sticky top-0 z-[90] flex items-center justify-center gap-2 bg-[#b42323] px-4 py-2 text-center text-xs font-bold text-white">
      <WifiOff className="h-4 w-4 shrink-0" />
      You are offline. TapRide needs an internet connection — scans, top-ups and tickets cannot be recorded until you reconnect.
    </div>
  );
}
