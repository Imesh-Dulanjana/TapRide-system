import { useState, type FormEvent, type ReactNode } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { api, errorText } from '../../lib/api';
import { useAuth } from '../../lib/auth';
import { ROLE_HOME, type LoginResponse, type OtpResponse } from '../../lib/types';
import { Alert, Button, Field, Input } from '../../components/ui';
import ConnectionBanner from '../../components/ConnectionBanner';

export type AuthMode = 'login' | 'register' | 'register-owner' | 'forgot';

const PASSWORD_HINT = 'At least 8 characters with a letter and a number.';

function Shell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="min-h-screen bg-[linear-gradient(112deg,#1849d0_0%,#1749d5_52%,#0e35ad_100%)]">
      <ConnectionBanner />
      <div className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-4 py-10">
        <Link to="/" className="mb-6 inline-flex items-center gap-2 text-sm font-bold text-white/90 hover:text-white">
          <ArrowLeft className="h-4 w-4" /> TapRide home
        </Link>
        <div className="rounded-3xl bg-white p-6 shadow-2xl sm:p-8">
          <div className="mb-5 flex items-center gap-3">
            <img src="/logo.jpeg" alt="" className="h-10 w-10 rounded-xl" />
            <div>
              <h1 className="font-['Manrope',sans-serif] text-xl font-extrabold">{title}</h1>
              <p className="text-xs text-[#6e7a91]">{subtitle}</p>
            </div>
          </div>
          {children}
        </div>
      </div>
    </div>
  );
}

export default function AuthPage({ mode }: { mode: AuthMode }) {
  const { user, signIn, acceptSession } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;

  if (user) return <Navigate to={user.must_change_password ? '/change-password' : ROLE_HOME[user.role]} replace />;

  if (mode === 'login') {
    return (
      <Shell title="Sign in" subtitle="Passengers, crew, bus owners and administrators">
        <LoginForm
          onSubmit={async (id, pw) => {
            const me = await signIn(id, pw);
            navigate(me.must_change_password ? '/change-password' : from && from.startsWith(ROLE_HOME[me.role]) ? from : ROLE_HOME[me.role], { replace: true });
          }}
        />
        <div className="mt-5 space-y-1 text-center text-sm">
          <p><Link className="font-bold text-[#2156e8]" to="/forgot-password">Forgot password?</Link></p>
          <p className="text-[#6e7a91]">New passenger? <Link className="font-bold text-[#2156e8]" to="/register">Create an account</Link></p>
          <p className="text-[#6e7a91]">Bus operator? <Link className="font-bold text-[#2156e8]" to="/register/owner">Register your business</Link></p>
          <p className="text-[#6e7a91]">Need help? <Link className="font-bold text-[#2156e8]" to="/faq">Read the FAQ</Link></p>
          <p className="pt-2 text-xs text-[#6e7a91]">Conductors and drivers get their account from their bus owner.</p>
        </div>
      </Shell>
    );
  }
  if (mode === 'forgot') {
    return (
      <Shell title="Reset password" subtitle="We send a one-time code to your mobile number">
        <ForgotFlow onDone={() => navigate('/login', { replace: true, state: null })} />
      </Shell>
    );
  }
  const owner = mode === 'register-owner';
  return (
    <Shell title={owner ? 'Register as a bus owner' : 'Create passenger account'} subtitle={owner ? 'Your business is reviewed by a TapRide administrator' : 'Pay bus fares from your TapRide wallet'}>
      <RegisterFlow
        owner={owner}
        onVerified={(response) => {
          const me = acceptSession(response);
          navigate(ROLE_HOME[me.role], { replace: true });
        }}
      />
      <p className="mt-5 text-center text-sm text-[#6e7a91]">Already registered? <Link className="font-bold text-[#2156e8]" to="/login">Sign in</Link></p>
    </Shell>
  );
}

function LoginForm({ onSubmit }: { onSubmit: (identifier: string, password: string) => Promise<void> }) {
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit(identifier.trim(), password);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <Alert tone="error">{error}</Alert>
      <Field label="Mobile number or email">
        <Input autoComplete="username" inputMode="email" required value={identifier} onChange={(e) => setIdentifier(e.target.value)} placeholder="07X XXX XXXX" />
      </Field>
      <Field label="Password">
        <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
      <Button type="submit" className="w-full" size="lg" busy={busy} disabled={!identifier || !password}>Sign in</Button>
    </form>
  );
}

function DevOtpNote({ otp }: { otp?: string }) {
  if (!otp) return null;
  return (
    <Alert tone="warning">
      Development mode: no SMS gateway is configured, so the code is shown here: <b className="font-mono">{otp}</b>
    </Alert>
  );
}

function RegisterFlow({ owner, onVerified }: { owner: boolean; onVerified: (r: LoginResponse) => void }) {
  const [form, setForm] = useState({ full_name: '', mobile: '', nic: '', email: '', password: '', confirm: '', business_name: '', brn: '' });
  const [step, setStep] = useState<'details' | 'otp'>('details');
  const [otp, setOtp] = useState<OtpResponse | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const register = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (form.password !== form.confirm) {
      setError('Passwords do not match.');
      return;
    }
    if (owner && !form.email.trim()) {
      setError('Email is required for bus owners (approval and settlement notices).');
      return;
    }
    setBusy(true);
    try {
      const body: Record<string, string | null> = {
        full_name: form.full_name.trim(), mobile: form.mobile.trim(), nic: form.nic.trim(),
        email: form.email.trim() || null, password: form.password,
      };
      if (owner) {
        body.business_name = form.business_name.trim();
        body.brn = form.brn.trim() || null;
      }
      const res = await api.post<OtpResponse>(owner ? '/api/v1/auth/register/owner' : '/api/v1/auth/register', body);
      setOtp(res);
      setStep('otp');
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const verify = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onVerified(await api.post<LoginResponse>('/api/v1/auth/verify-otp', { mobile: form.mobile.trim(), code: code.trim() }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const resend = async () => {
    setError(null);
    setInfo(null);
    try {
      const res = await api.post<OtpResponse>('/api/v1/auth/resend-otp', { mobile: form.mobile.trim() });
      setOtp(res);
      setInfo('A new code was sent.');
    } catch (err) {
      setError(errorText(err));
    }
  };

  if (step === 'otp') {
    return (
      <form onSubmit={verify} className="space-y-4">
        <p className="text-sm text-[#4f5b71]">Enter the 6-digit code sent to <b>{form.mobile}</b>. It expires in 5 minutes.</p>
        <DevOtpNote otp={otp?.dev_otp} />
        <Alert tone="error">{error}</Alert>
        <Alert tone="success">{info}</Alert>
        <Field label="Verification code">
          <Input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} className="text-center font-mono text-lg tracking-[0.4em]" />
        </Field>
        <Button type="submit" size="lg" className="w-full" busy={busy} disabled={code.length !== 6}>Verify and continue</Button>
        <div className="flex justify-between text-sm">
          <button type="button" className="font-bold text-[#2156e8]" onClick={() => setStep('details')}>Change details</button>
          <button type="button" className="font-bold text-[#2156e8]" onClick={resend}>Resend code</button>
        </div>
      </form>
    );
  }

  return (
    <form onSubmit={register} className="space-y-3">
      <Alert tone="error">{error}</Alert>
      <Field label="Full name"><Input required value={form.full_name} onChange={set('full_name')} autoComplete="name" /></Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Mobile number"><Input required inputMode="tel" placeholder="07X XXX XXXX" value={form.mobile} onChange={set('mobile')} autoComplete="tel" /></Field>
        <Field label="NIC number" hint="Old (9 digits + V/X) or new (12 digits)"><Input required value={form.nic} onChange={set('nic')} /></Field>
      </div>
      <Field label={owner ? 'Email' : 'Email (optional, for receipts)'}><Input type="email" value={form.email} onChange={set('email')} autoComplete="email" /></Field>
      {owner && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Business name"><Input required value={form.business_name} onChange={set('business_name')} /></Field>
          <Field label="Business registration no. (optional)"><Input value={form.brn} onChange={set('brn')} /></Field>
        </div>
      )}
      <Field label="Password" hint={PASSWORD_HINT}><Input type="password" required value={form.password} onChange={set('password')} autoComplete="new-password" /></Field>
      <Field label="Confirm password"><Input type="password" required value={form.confirm} onChange={set('confirm')} autoComplete="new-password" /></Field>
      <p className="text-xs text-[#6e7a91]">Your mobile number and NIC are stored encrypted and are only used to identify your account.</p>
      <Button type="submit" size="lg" className="w-full" busy={busy}>Send verification code</Button>
    </form>
  );
}

function ForgotFlow({ onDone }: { onDone: () => void }) {
  const [mobile, setMobile] = useState('');
  const [otp, setOtp] = useState<OtpResponse | null>(null);
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const start = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setOtp(await api.post<OtpResponse>('/api/v1/auth/password/forgot', { mobile: mobile.trim() }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const finish = async (e: FormEvent) => {
    e.preventDefault();
    if (password !== confirm) {
      setError('Passwords do not match.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.post('/api/v1/auth/password/reset', { mobile: mobile.trim(), code: code.trim(), new_password: password });
      setDone(true);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  if (done) {
    return (
      <div className="space-y-4">
        <Alert tone="success">Your password was changed. Sign in with the new password.</Alert>
        <Button className="w-full" onClick={onDone}>Go to sign in</Button>
      </div>
    );
  }
  if (!otp) {
    return (
      <form onSubmit={start} className="space-y-4">
        <Alert tone="error">{error}</Alert>
        <Field label="Registered mobile number"><Input inputMode="tel" value={mobile} onChange={(e) => setMobile(e.target.value)} /></Field>
        <Button type="submit" size="lg" className="w-full" busy={busy} disabled={!mobile.trim()}>Send code</Button>
      </form>
    );
  }
  return (
    <form onSubmit={finish} className="space-y-4">
      <p className="text-sm text-[#4f5b71]">If <b>{mobile}</b> is registered, a 6-digit code was sent to it.</p>
      <DevOtpNote otp={otp.dev_otp} />
      <Alert tone="error">{error}</Alert>
      <Field label="Code"><Input inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} /></Field>
      <Field label="New password" hint={PASSWORD_HINT}><Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" /></Field>
      <Field label="Confirm new password"><Input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" /></Field>
      <Button type="submit" size="lg" className="w-full" busy={busy} disabled={code.length !== 6 || !password}>Change password</Button>
    </form>
  );
}
