import { useEffect, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react';
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from 'lucide-react';
import { BADGE, cx, statusColor, type BadgeColor } from '../lib/style';

type Variant = 'primary' | 'secondary' | 'danger' | 'ghost' | 'success';

const VARIANTS: Record<Variant, string> = {
  primary: 'bg-[#2156e8] text-white hover:bg-[#1644ca] shadow-[0_5px_14px_#2156e82b] disabled:bg-[#9fb4ee]',
  secondary: 'bg-white text-[#14213d] border border-[#d9e1ee] hover:bg-[#f5f8fd] disabled:text-[#9aa6ba]',
  danger: 'bg-[#d93a3a] text-white hover:bg-[#bd2b2b] disabled:bg-[#eba7a7]',
  success: 'bg-[#13955a] text-white hover:bg-[#0f7c4a] disabled:bg-[#8fcfb1]',
  ghost: 'bg-transparent text-[#2156e8] hover:bg-[#eef3ff] disabled:text-[#9aa6ba]',
};

export function Button({
  variant = 'primary', busy = false, size = 'md', className, children, disabled, ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean; size?: 'sm' | 'md' | 'lg' }) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || busy}
      className={cx(
        'inline-flex items-center justify-center gap-2 rounded-lg font-bold transition disabled:cursor-not-allowed',
        size === 'sm' && 'min-h-8 px-3 text-xs',
        size === 'md' && 'min-h-10 px-4 text-sm',
        size === 'lg' && 'min-h-12 px-5 text-base',
        VARIANTS[variant],
        className,
      )}
    >
      {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Card({ className, children, title, actions, subtitle }: {
  className?: string; children: ReactNode; title?: ReactNode; actions?: ReactNode; subtitle?: ReactNode;
}) {
  return (
    <section className={cx('rounded-2xl border border-[#e4eaf3] bg-white p-5 shadow-[0_6px_20px_#14213d0a]', className)}>
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && <h2 className="font-['Manrope',sans-serif] text-base font-extrabold text-[#14213d]">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-[#6e7a91]">{subtitle}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="font-['Manrope',sans-serif] text-2xl font-extrabold tracking-[-0.5px] text-[#14213d]">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-[#6e7a91]">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function Field({ label, hint, error, children, className }: {
  label: string; hint?: ReactNode; error?: string | null; children: ReactNode; className?: string;
}) {
  return (
    <label className={cx('block', className)}>
      <span className="mb-1.5 block text-xs font-bold text-[#3c4860]">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-xs text-[#6e7a91]">{hint}</span>}
      {error && <span className="mt-1 block text-xs font-semibold text-[#c62828]">{error}</span>}
    </label>
  );
}

const inputClass =
  'w-full rounded-lg border border-[#d9e1ee] bg-white px-3 py-2.5 text-sm text-[#14213d] outline-none transition placeholder:text-[#9aa6ba] focus:border-[#2156e8] focus:ring-3 focus:ring-[#2156e822] disabled:bg-[#f5f8fd]';

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx(inputClass, props.className)} />;
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={cx(inputClass, 'pr-8', props.className)} />;
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={cx(inputClass, props.className)} />;
}

type Tone = 'info' | 'success' | 'warning' | 'error';
const TONE: Record<Tone, { box: string; icon: ReactNode }> = {
  info: { box: 'border-[#c9d8fb] bg-[#eef3ff] text-[#1b3f9e]', icon: <Info className="h-4 w-4 shrink-0" /> },
  success: { box: 'border-[#bde5cf] bg-[#eafaf1] text-[#0f6b40]', icon: <CheckCircle2 className="h-4 w-4 shrink-0" /> },
  warning: { box: 'border-[#f3dba6] bg-[#fff8e6] text-[#8a5a00]', icon: <AlertTriangle className="h-4 w-4 shrink-0" /> },
  error: { box: 'border-[#f2c4c4] bg-[#fdeeee] text-[#a32020]', icon: <XCircle className="h-4 w-4 shrink-0" /> },
};

export function Alert({ tone = 'info', children, className, onClose }: {
  tone?: Tone; children: ReactNode; className?: string; onClose?: () => void;
}) {
  if (!children) return null;
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={cx('flex items-start gap-2 rounded-xl border px-3 py-2.5 text-sm', TONE[tone].box, className)}>
      <span className="mt-0.5">{TONE[tone].icon}</span>
      <div className="min-w-0 flex-1">{children}</div>
      {onClose && (
        <button type="button" onClick={onClose} aria-label="Dismiss" title="Dismiss" className="opacity-70 hover:opacity-100">
          <X className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}


export function Badge({ color = "gray", children }: { color?: BadgeColor; children: ReactNode }) {
  return <span className={cx('inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-bold uppercase tracking-wide', BADGE[color])}>{children}</span>;
}

export function StatusBadge({ status }: { status: string }) {
  return <Badge color={statusColor(status)}>{status.replace(/_/g, ' ')}</Badge>;
}

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-[#6e7a91]" role="status">
      <Loader2 className="h-5 w-5 animate-spin" /> {label}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-[#d9e1ee] px-4 py-8 text-center">
      <p className="text-sm font-bold text-[#3c4860]">{title}</p>
      {children && <div className="mt-1 text-xs text-[#6e7a91]">{children}</div>}
    </div>
  );
}

/** Loading / error wrapper for useApi results. */
export function Loadable<T>({ state, children, label }: {
  state: { data: T | null; error: string | null; loading: boolean; reload: () => void };
  children: (data: T) => ReactNode;
  label?: string;
}) {
  if (state.error && !state.data) {
    return (
      <Alert tone="error">
        {state.error}{' '}
        <button type="button" className="font-bold underline" onClick={state.reload}>Try again</button>
      </Alert>
    );
  }
  if (!state.data) return <Spinner label={label} />;
  return (
    <>
      {state.error && <Alert tone="error" className="mb-3">{state.error}</Alert>}
      {children(state.data)}
    </>
  );
}

export function Modal({ open, title, onClose, children, footer, wide }: {
  open: boolean; title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[100] flex items-end justify-center bg-[#0b1530]/50 p-0 sm:items-center sm:p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className={cx('max-h-[92vh] w-full overflow-y-auto rounded-t-2xl bg-white shadow-2xl sm:rounded-2xl', wide ? 'sm:max-w-3xl' : 'sm:max-w-lg')}>
        <div className="sticky top-0 flex items-center justify-between border-b border-[#e4eaf3] bg-white px-5 py-3">
          <h2 className="font-['Manrope',sans-serif] text-base font-extrabold">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" title="Close" className="rounded-lg p-1 text-[#6e7a91] hover:bg-[#f5f8fd]">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-[#e4eaf3] px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: 'blue' | 'green' | 'amber' | 'red' }) {
  const color = tone === 'green' ? 'text-[#0f7c4a]' : tone === 'amber' ? 'text-[#94600a]' : tone === 'red' ? 'text-[#b42323]' : 'text-[#14213d]';
  return (
    <div className="rounded-2xl border border-[#e4eaf3] bg-white p-4">
      <p className="text-[11px] font-bold uppercase tracking-wide text-[#6e7a91]">{label}</p>
      <p className={cx("mt-1 font-['Manrope',sans-serif] text-xl font-extrabold", color)}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-[#6e7a91]">{hint}</p>}
    </div>
  );
}

export function Table({ head, children, empty }: { head: ReactNode[]; children: ReactNode; empty?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-xl border border-[#e4eaf3]">
      <table className="w-full min-w-[560px] text-left text-sm">
        <thead className="bg-[#f5f8fd] text-[11px] uppercase tracking-wide text-[#6e7a91]">
          <tr>{head.map((h, i) => <th key={i} className="px-3 py-2.5 font-bold">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-[#eef2f7]">{children}</tbody>
      </table>
      {empty && <p className="px-3 py-6 text-center text-sm text-[#6e7a91]">No records found.</p>}
    </div>
  );
}

export function Td({ children, className }: { children: ReactNode; className?: string }) {
  return <td className={cx('px-3 py-2.5 align-top', className)}>{children}</td>;
}

export function Tabs<T extends string>({ value, onChange, options }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: string }[];
}) {
  return (
    <div className="mb-4 inline-flex flex-wrap gap-1 rounded-xl bg-[#eef2f8] p-1" role="tablist">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="tab"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={cx('rounded-lg px-3 py-1.5 text-xs font-bold transition', value === o.value ? 'bg-white text-[#2156e8] shadow' : 'text-[#55627a] hover:text-[#14213d]')}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
