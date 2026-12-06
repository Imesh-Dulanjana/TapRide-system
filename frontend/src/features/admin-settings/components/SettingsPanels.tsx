import {
  CURRENCIES,
  DEFAULT_ROLES,
  DIGEST_FREQUENCIES,
  GATEWAYS,
  LANGUAGES,
  SETTLEMENT_SCHEDULES,
  TIME_ZONES,
} from '../data/options';
import type {
  GeneralSettings,
  NotificationSettings,
  OperationalPreferences,
  PaymentSettings,
  RouteSettings,
  SaveableCategory,
  SecuritySettings,
  SettingsFormErrors,
  UserManagementSettings,
} from '../types';
import { NumberField, PanelSection, SelectField, TextField, ToggleSwitch } from './fields';

// "August 29, 2026 - 02:14 PM" style, always in Asia/Colombo time so the
// design's date renders identically whatever the browser's time zone is.
function formatInColombo(isoTimestamp: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Colombo',
    month: 'long',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  }).formatToParts(new Date(isoTimestamp));
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? '';
  return `${part('month')} ${part('day')}, ${part('year')} - ${part('hour')}:${part('minute')} ${part('dayPeriod')}`;
}

interface PanelShellProps {
  title: string;
  subtitle: string;
  category: SaveableCategory;
  dirty: boolean;
  saving: boolean;
  onSave: (category: SaveableCategory) => void;
  children: React.ReactNode;
}

/** White settings card with the panel header and the always-enabled Save bar. */
function PanelShell({ title, subtitle, category, dirty, saving, onSave, children }: PanelShellProps) {
  return (
    <div className="rounded-xl border border-[#e4eaf3] bg-white">
      <div className="border-b border-[#edf1f7] px-5 pt-5 pb-4 sm:px-6">
        <h2 className="font-['Manrope',sans-serif] text-[15px] font-extrabold text-[#14213d]">{title}</h2>
        <p className="mt-0.5 text-[11px] text-[#8a96a9]">{subtitle}</p>
      </div>
      <div className="px-5 sm:px-6">{children}</div>
      <div className="flex flex-col-reverse items-stretch gap-3 border-t border-[#edf1f7] px-5 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <p aria-live="polite" className="flex items-center gap-2 text-[11px] font-semibold text-[#8a96a9]">
          <span
            aria-hidden="true"
            className={`h-2 w-2 rounded-full transition ${dirty ? 'bg-[#f0a431]' : 'bg-[#d3dce9]'}`}
          />
          {dirty ? 'Unsaved changes' : 'All changes saved'}
        </p>
        <button
          type="button"
          onClick={() => onSave(category)}
          disabled={saving}
          className="inline-flex h-10 cursor-pointer items-center justify-center rounded-lg bg-[#2156e8] px-6 text-[12px] font-bold text-white shadow-[0_5px_14px_#2156e82b] transition hover:bg-[#1644ca] disabled:cursor-wait disabled:opacity-70"
        >
          {saving ? 'Saving…' : 'Save Changes'}
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// General Settings — the only panel with a Figma design; matches it closely.
// ---------------------------------------------------------------------------

interface GeneralPanelProps {
  general: GeneralSettings;
  operational: OperationalPreferences;
  lastUpdatedAt: string;
  errors: SettingsFormErrors;
  dirty: boolean;
  saving: boolean;
  onUpdateGeneral: (patch: Partial<GeneralSettings>) => void;
  onUpdateOperational: (patch: Partial<OperationalPreferences>) => void;
  onSave: (category: SaveableCategory) => void;
}

export function GeneralSettingsPanel({
  general,
  operational,
  lastUpdatedAt,
  errors,
  dirty,
  saving,
  onUpdateGeneral,
  onUpdateOperational,
  onSave,
}: GeneralPanelProps) {
  return (
    <PanelShell
      title="General Settings"
      subtitle="Manage basic system configuration and administrator preferences."
      category="general"
      dirty={dirty}
      saving={saving}
      onSave={onSave}
    >
      <PanelSection title="System Information">
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            id="system-name"
            label="System Name"
            value={general.systemName}
            error={errors.systemName}
            onChange={(value) => onUpdateGeneral({ systemName: value })}
          />
          <SelectField
            id="time-zone"
            label="Time Zone"
            value={general.timeZone}
            options={TIME_ZONES}
            error={errors.timeZone}
            onChange={(value) => onUpdateGeneral({ timeZone: value })}
          />
          <SelectField
            id="currency"
            label="Currency"
            value={general.currency}
            options={CURRENCIES}
            error={errors.currency}
            onChange={(value) => onUpdateGeneral({ currency: value })}
          />
          <SelectField
            id="language"
            label="Language"
            value={general.language}
            options={LANGUAGES}
            error={errors.language}
            onChange={(value) => onUpdateGeneral({ language: value })}
          />
        </div>
      </PanelSection>

      <PanelSection title="Operational Preferences">
        <div className="divide-y divide-[#f0f3f8]">
          <ToggleSwitch
            id="toggle-monitoring"
            label="Enable real-time monitoring"
            description="Allow administrators to view live fleet and transaction activity. (Stored preference only — not enforced by this prototype.)"
            checked={operational.realTimeMonitoring}
            onChange={(checked) => onUpdateOperational({ realTimeMonitoring: checked })}
          />
          <ToggleSwitch
            id="toggle-settlement"
            label="Automatic settlement processing"
            description="Automatically process eligible operator settlements each day. (Stored preference only — not enforced by this prototype.)"
            checked={operational.automaticSettlement}
            onChange={(checked) => onUpdateOperational({ automaticSettlement: checked })}
          />
          <ToggleSwitch
            id="toggle-route-approval"
            label="Require approval for route changes"
            description="Route and fare changes require administrator approval before publishing. (Stored preference only — not enforced by this prototype.)"
            checked={operational.requireRouteApproval}
            onChange={(checked) => onUpdateOperational({ requireRouteApproval: checked })}
          />
        </div>
        <div className="mt-4 max-w-xs">
          <NumberField id="op-timeout" label="Open journey time limit" suffix="hours" min={1} value={operational.openJourneyTimeoutHours} onChange={(value) => onUpdateOperational({ openJourneyTimeoutHours: value })} />
          <p className="mt-1 text-[11px] text-[#6e7a91]">Journeys still open after this become exceptions for review; the hold stays until an administrator decides.</p>
        </div>
      </PanelSection>

      <PanelSection title="Maintenance">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-[10px] font-bold tracking-wider text-[#6e7a91] uppercase">
              Last Configuration Update
            </p>
            <p className="mt-1 text-[12.5px] font-bold text-[#14213d]">
              {formatInColombo(lastUpdatedAt)}
            </p>
          </div>
        </div>
      </PanelSection>
    </PanelShell>
  );
}

// ---------------------------------------------------------------------------
// Inferred panels (not in the Figma) — lean, using the same components.
// ---------------------------------------------------------------------------

interface PanelProps<T> {
  values: T;
  dirty: boolean;
  saving: boolean;
  onChange: (patch: Partial<T>) => void;
  onSave: (category: SaveableCategory) => void;
}

export function NotificationsPanel({ values, dirty, saving, onChange, onSave }: PanelProps<NotificationSettings>) {
  return (
    <PanelShell
      title="Notifications"
      subtitle="Manage system notifications, alerts and administrative communication preferences."
      category="notifications"
      dirty={dirty}
      saving={saving}
      onSave={onSave}
    >
      <PanelSection title="Alert Channels">
        <div className="divide-y divide-[#f0f3f8]">
          <ToggleSwitch id="notif-email" label="Email alerts" description="Send receipts, top-up confirmations and low-balance emails through Brevo." checked={values.emailAlerts} onChange={(checked) => onChange({ emailAlerts: checked })} />
          <ToggleSwitch id="notif-sms" label="SMS alerts" description="Send critical alerts by SMS. (Stored preference only — not enforced by this prototype.) No SMS gateway is configured." checked={values.smsAlerts} onChange={(checked) => onChange({ smsAlerts: checked })} />
          <ToggleSwitch id="notif-settlement" label="Settlement notifications" description="Notify operators when settlements are processed. (Stored preference only — not enforced by this prototype.)" checked={values.settlementNotifications} onChange={(checked) => onChange({ settlementNotifications: checked })} />
          <ToggleSwitch id="notif-security" label="Security alerts" description="Email users when their password is changed or reset." checked={values.securityAlerts} onChange={(checked) => onChange({ securityAlerts: checked })} />
        </div>
      </PanelSection>
      <PanelSection title="Summary Reports">
        <div className="max-w-sm">
          <SelectField id="notif-digest" label="Digest Frequency" value={values.digestFrequency} options={DIGEST_FREQUENCIES} onChange={(value) => onChange({ digestFrequency: value })} />
          <p className="mt-1 text-[11px] text-[#6e7a91]">Stored preference only — no digest is sent by this prototype.</p>
        </div>
        <div className="mt-4 max-w-xs">
          <NumberField id="notif-low" label="Low-balance alert below" suffix="LKR" value={values.lowBalanceThreshold} onChange={(value) => onChange({ lowBalanceThreshold: value })} />
        </div>
      </PanelSection>
    </PanelShell>
  );
}

export function SecurityPanel({ values, dirty, saving, onChange, onSave }: PanelProps<SecuritySettings>) {
  return (
    <PanelShell
      title="Security"
      subtitle="System security preferences and access-related controls."
      category="security"
      dirty={dirty}
      saving={saving}
      onSave={onSave}
    >
      <PanelSection title="Session Policy">
        <p className="mb-3 text-[12px] text-[#4f5b71]">Sign-in sessions expire after 24 hours for passengers and 8 hours for staff. Changing or resetting a password signs the user out everywhere.</p>
        <div className="grid gap-4 sm:grid-cols-2">
          <NumberField id="sec-expiry" label="Password Expiry" suffix="days" value={values.passwordExpiryDays} onChange={(value) => onChange({ passwordExpiryDays: value })} />
        </div>
        <p className="mt-1 text-[11px] text-[#6e7a91]">Password expiry is a stored preference only — not enforced by this prototype.</p>
      </PanelSection>
    </PanelShell>
  );
}

export function UserManagementPanel({ values, dirty, saving, onChange, onSave }: PanelProps<UserManagementSettings>) {
  return (
    <PanelShell
      title="User Management"
      subtitle="Manage user access, roles, permissions and account configuration."
      category="user-management"
      dirty={dirty}
      saving={saving}
      onSave={onSave}
    >
      <PanelSection title="Account Defaults">
        <div className="max-w-sm">
          <SelectField id="um-role" label="Default New-User Role" value={values.defaultNewUserRole} options={DEFAULT_ROLES} onChange={(value) => onChange({ defaultNewUserRole: value })} />
          <p className="mt-1 text-[11px] text-[#6e7a91]">Stored preference only — TapRide roles are fixed (passenger, conductor, driver, owner, admin).</p>
        </div>
      </PanelSection>
      <PanelSection title="Access Rules">
        <div className="divide-y divide-[#f0f3f8]">
          <ToggleSwitch id="um-verify" label="Require email verification" description="New users must verify their email address before first sign-in. (Stored preference only — not enforced by this prototype.) Mobile numbers are always verified by OTP." checked={values.requireEmailVerification} onChange={(checked) => onChange({ requireEmailVerification: checked })} />
          <ToggleSwitch id="um-approve" label="Auto-approve bus owners" description="Approve bus owner accounts automatically after OTP verification. Buses still need approval." checked={values.autoApproveBusOwners} onChange={(checked) => onChange({ autoApproveBusOwners: checked })} />
          <ToggleSwitch id="um-concurrent" label="Allow concurrent sessions" description="Let a user stay signed in on more than one device at a time. (Stored preference only — not enforced by this prototype.)" checked={values.allowConcurrentSessions} onChange={(checked) => onChange({ allowConcurrentSessions: checked })} />
        </div>
      </PanelSection>
    </PanelShell>
  );
}

export function PaymentPanel({ values, dirty, saving, onChange, onSave }: PanelProps<PaymentSettings>) {
  return (
    <PanelShell
      title="Payment Settings"
      subtitle="Payment gateway integration and payment-related preferences."
      category="payment"
      dirty={dirty}
      saving={saving}
      onSave={onSave}
    >
      {/* Deliberately no secret fields: API keys/tokens are handled server-side only. */}
      <PanelSection title="Gateway">
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField id="pay-gateway" label="Primary Gateway" value={values.primaryGateway} options={GATEWAYS} onChange={(value) => onChange({ primaryGateway: value })} />
          <SelectField id="pay-schedule" label="Settlement Schedule" value={values.settlementSchedule} options={SETTLEMENT_SCHEDULES} onChange={(value) => onChange({ settlementSchedule: value })} />
        </div>
        <p className="mt-2 text-[11px] text-[#6e7a91]">Settlement schedule and minimum amount are stored preferences; payouts are recorded manually on the Payouts page.</p>
      </PanelSection>
      <PanelSection title="Payment Rules">
        <div className="divide-y divide-[#f0f3f8]">
          <ToggleSwitch id="pay-cards" label="Enable card payments" description="Allow passengers to top up their wallet by card through Stripe (test mode). When off, top-ups are refused." checked={values.enableCardPayments} onChange={(checked) => onChange({ enableCardPayments: checked })} />
        </div>
        <div className="mt-4 max-w-xs">
          <NumberField id="pay-min" label="Minimum Settlement Amount" suffix="LKR" value={values.minimumSettlementAmount} onChange={(value) => onChange({ minimumSettlementAmount: value })} />
        </div>
      </PanelSection>
    </PanelShell>
  );
}

export function RoutePanel({ values, dirty, saving, onChange, onSave }: PanelProps<RouteSettings>) {
  return (
    <PanelShell
      title="Route Settings"
      subtitle="System-wide route management preferences and operational settings."
      category="route"
      dirty={dirty}
      saving={saving}
      onSave={onSave}
    >
      <PanelSection title="Route Operations">
        <div className="divide-y divide-[#f0f3f8]">
          <ToggleSwitch id="route-create" label="Allow route creation" description="Let authorised operators propose new bus routes. (Stored preference only — not enforced by this prototype.) Routes are created by administrators." checked={values.allowRouteCreation} onChange={(checked) => onChange({ allowRouteCreation: checked })} />
          <ToggleSwitch id="route-publish" label="Auto-publish fares" description="Publish fare changes immediately. (Stored preference only — not enforced by this prototype.) Fare changes saved by an administrator apply to new journeys at once." checked={values.autoPublishFares} onChange={(checked) => onChange({ autoPublishFares: checked })} />
        </div>
      </PanelSection>
      <PanelSection title="Fare Defaults">
        <div className="grid gap-4 sm:grid-cols-2">
          <NumberField id="route-grace" label="Route Change Grace Period" suffix="hrs" value={values.routeChangeGraceHours} onChange={(value) => onChange({ routeChangeGraceHours: value })} />
          <SelectField id="route-currency" label="Default Fare Currency" value={values.defaultFareCurrency} options={CURRENCIES} onChange={(value) => onChange({ defaultFareCurrency: value })} />
        </div>
        <p className="mt-1 text-[11px] text-[#6e7a91]">The grace period is a stored preference only.</p>
      </PanelSection>
    </PanelShell>
  );
}
