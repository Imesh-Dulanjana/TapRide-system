export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ');
}

export const BADGE: Record<string, string> = {
  green: 'bg-[#e3f7ec] text-[#0f7c4a]',
  blue: 'bg-[#e7eefe] text-[#1d4ed8]',
  amber: 'bg-[#fff3d6] text-[#94600a]',
  red: 'bg-[#fde4e4] text-[#b42323]',
  gray: 'bg-[#eef1f6] text-[#55627a]',
};

export function statusColor(status: string): BadgeColor {
  const s = status.toLowerCase();
  if (['active', 'approved', 'completed', 'sent', 'connected', 'resolved', 'recorded', 'in-transit'].includes(s)) return 'green';
  if (['in_progress', 'initiated', 'processing', 'queued', 'on hold', 'in progress', 'pending'].includes(s)) return 'blue';
  if (['pending_verification', 'not_configured', 'idle', 'refunded', 'expired', 'cancelled', 'inactive'].includes(s)) return 'amber';
  if (['exception', 'failed', 'rejected', 'suspended', 'open', 'maintenance', 'no_recipient'].includes(s)) return 'red';
  return 'gray';
}

export type BadgeColor = keyof typeof BADGE;
