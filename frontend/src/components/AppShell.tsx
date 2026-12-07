import { useState, type ReactNode } from 'react';
import { NavLink, Navigate, Outlet, useLocation } from 'react-router-dom';
import {
  AlertOctagon, BarChart3, HelpCircle, Bus, ClipboardList, Coins, FileText, Home, KeyRound, LogOut, Mail, Map, Menu,
  QrCode, Receipt, ScanLine, Settings, ShieldCheck, Ticket, UserCog, Users, Wallet, X,
} from 'lucide-react';
import { useAuth } from '../lib/auth';
import { ROLE_HOME, ROLE_LABEL, type Role } from '../lib/types';
import { cx } from '../lib/style';
import { Spinner } from './ui';

interface NavItem {
  to: string;
  label: string;
  icon: ReactNode;
  end?: boolean;
}

const i = (C: typeof Home) => <C className="h-[18px] w-[18px]" />;

const NAV: Record<Role, NavItem[]> = {
  passenger: [
    { to: '/passenger', label: 'Home', icon: i(Home), end: true },
    { to: '/passenger/scan', label: 'Scan', icon: i(ScanLine) },
    { to: '/passenger/topup', label: 'Top up', icon: i(Wallet) },
    { to: '/passenger/history', label: 'History', icon: i(Receipt) },
    { to: '/passenger/profile', label: 'Profile', icon: i(UserCog) },
  ],
  conductor: [
    { to: '/conductor', label: 'Dashboard', icon: i(Home), end: true },
    { to: '/conductor/bus-qr', label: 'Bus QR', icon: i(QrCode) },
    { to: '/conductor/assist', label: 'Assist', icon: i(ScanLine) },
    { to: '/conductor/cash', label: 'Cash ticket', icon: i(Ticket) },
    { to: '/conductor/account', label: 'Account', icon: i(KeyRound) },
  ],
  driver: [
    { to: '/driver', label: 'Dashboard', icon: i(Home), end: true },
    { to: '/driver/account', label: 'Account', icon: i(KeyRound) },
  ],
  owner: [
    { to: '/owner', label: 'Dashboard', icon: i(Home), end: true },
    { to: '/owner/fleet', label: 'Fleet', icon: i(Bus) },
    { to: '/owner/crew', label: 'Crew', icon: i(Users) },
    { to: '/owner/reports', label: 'Reports', icon: i(FileText) },
    { to: '/owner/settlements', label: 'Settlements', icon: i(Coins) },
    { to: '/owner/account', label: 'Account', icon: i(KeyRound) },
  ],
  admin: [
    { to: '/admin', label: 'Overview', icon: i(BarChart3), end: true },
    { to: '/admin/approvals', label: 'Approvals', icon: i(ShieldCheck) },
    { to: '/admin/routes', label: 'Routes & fares', icon: i(Map) },
    { to: '/admin/users', label: 'Users', icon: i(Users) },
    { to: '/admin/exceptions', label: 'Exceptions', icon: i(AlertOctagon) },
    { to: '/admin/transactions', label: 'Transactions', icon: i(ClipboardList) },
    { to: '/admin/payouts', label: 'Payouts', icon: i(Coins) },
    { to: '/admin/notifications', label: 'Emails', icon: i(Mail) },
    { to: '/admin/settings', label: 'Settings & audit', icon: i(Settings) },
    { to: '/admin/account', label: 'Account', icon: i(KeyRound) },
  ],
};

/** Requires a signed-in user with one of ``roles``; forces a password change first. */
export function RequireRole({ roles }: { roles: Role[] }) {
  const { user, checking } = useAuth();
  const location = useLocation();
  if (checking) return <Spinner label="Checking your session…" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (user.must_change_password && location.pathname !== '/change-password') {
    return <Navigate to="/change-password" replace />;
  }
  if (!roles.includes(user.role)) return <Navigate to={ROLE_HOME[user.role]} replace />;
  return <Outlet />;
}

export default function AppShell() {
  const { user, signOut } = useAuth();
  const [open, setOpen] = useState(false);
  if (!user) return null;
  const items = NAV[user.role];
  const mobileTabs = user.role === 'passenger' || user.role === 'conductor';

  return (
    <div className="min-h-screen bg-[#f5f8fd] text-[#14213d]">
      <header className="sticky top-0 z-40 border-b border-[#e4eaf3] bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-3 px-4">
          {!mobileTabs && (
            <button type="button" className="rounded-lg p-1.5 lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu" title="Open menu">
              <Menu className="h-5 w-5" />
            </button>
          )}
          <NavLink to={ROLE_HOME[user.role]} className="flex items-center gap-2 font-['Manrope',sans-serif] text-lg font-extrabold">
            <img src="/logo.jpeg" alt="" className="h-7 w-7 rounded-lg" /> TapRide
          </NavLink>
          <span className="hidden rounded-full bg-[#eef3ff] px-2 py-0.5 text-[11px] font-bold text-[#2156e8] sm:inline">{ROLE_LABEL[user.role]}</span>
          <div className="ml-auto flex items-center gap-3">
            <span className="hidden max-w-[220px] truncate text-sm font-semibold sm:block">{user.full_name}</span>
            <NavLink to="/faq" title="Help and frequently asked questions" className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-bold text-[#2156e8] hover:bg-[#eef3ff]">
              <HelpCircle className="h-4 w-4" /> Help
            </NavLink>
            <button type="button" onClick={signOut} title="Sign out of TapRide on this device" className="inline-flex items-center gap-1.5 rounded-lg border border-[#d9e1ee] px-2.5 py-1.5 text-xs font-bold hover:bg-[#f5f8fd]">
              <LogOut className="h-4 w-4" /> Sign out
            </button>
          </div>
        </div>
      </header>

      <div className="mx-auto flex max-w-7xl">
        <aside className={cx('hidden w-60 shrink-0 border-r border-[#e4eaf3] bg-white lg:block', 'min-h-[calc(100vh-56px)]')}>
          <SideNav items={items} />
        </aside>
        {open && !mobileTabs && (
          <div className="fixed inset-0 z-50 bg-black/40 lg:hidden" onClick={() => setOpen(false)}>
            <aside className="h-full w-64 bg-white" onClick={(e) => e.stopPropagation()}>
              <div className="flex justify-end p-2">
                <button type="button" onClick={() => setOpen(false)} aria-label="Close menu" title="Close menu" className="p-1.5"><X className="h-5 w-5" /></button>
              </div>
              <SideNav items={items} onNavigate={() => setOpen(false)} />
            </aside>
          </div>
        )}
        <main className={cx('min-w-0 flex-1 px-4 py-5 sm:px-6', mobileTabs && 'pb-24 lg:pb-6')}>
          <Outlet />
        </main>
      </div>

      {mobileTabs && (
        <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-[#e4eaf3] bg-white lg:hidden" aria-label="Main">
          <div className="mx-auto grid max-w-lg" style={{ gridTemplateColumns: `repeat(${items.length}, 1fr)` }}>
            {items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) => cx('flex flex-col items-center gap-0.5 py-2 text-[10px] font-bold', isActive ? 'text-[#2156e8]' : 'text-[#6e7a91]')}
              >
                {item.icon}
                {item.label}
              </NavLink>
            ))}
          </div>
        </nav>
      )}
    </div>
  );
}

function SideNav({ items, onNavigate }: { items: NavItem[]; onNavigate?: () => void }) {
  return (
    <nav className="space-y-1 p-3" aria-label="Main">
      {items.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.end}
          onClick={onNavigate}
          className={({ isActive }) => cx(
            'flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-semibold transition',
            isActive ? 'bg-[#eef3ff] text-[#2156e8]' : 'text-[#4f5b71] hover:bg-[#f5f8fd]',
          )}
        >
          {item.icon}
          {item.label}
        </NavLink>
      ))}
    </nav>
  );
}
