import { api } from '../../../lib/api';
import type { AuditLogPage, SaveableCategory, SystemSettings } from '../types';

// Wire shapes follow docs/TAP-92-admin-settings-api-contract.md.
interface WireSettings extends Omit<SystemSettings, 'lastUpdatedAt'> {
  last_updated_at: string;
}

interface WireAuditLogPage {
  entries: AuditLogPage['entries'];
  total: number;
  page: number;
  page_size: number;
}

function wireToSettings(wire: WireSettings): SystemSettings {
  const { last_updated_at, ...rest } = wire;
  return { ...rest, lastUpdatedAt: last_updated_at };
}

export async function getSettings(): Promise<SystemSettings> {
  return wireToSettings(await api.get<WireSettings>('/api/v1/admin/settings'));
}

/**
 * Save the whole settings document. The server validates it, stores it and writes
 * the audit entries itself; the client never sends audit data.
 */
export async function saveSettings(
  settings: SystemSettings,
  _category: SaveableCategory,
  _changes: Array<{ field: string; from: string; to: string }>,
): Promise<SystemSettings> {
  void _category;
  void _changes;
  const { lastUpdatedAt, ...rest } = settings;
  return wireToSettings(await api.put<WireSettings>('/api/v1/admin/settings', { ...rest, last_updated_at: lastUpdatedAt }));
}

export async function getAuditLogs(page = 1): Promise<AuditLogPage> {
  const wire = await api.get<WireAuditLogPage>('/api/v1/admin/audit-logs', { page, page_size: 50 });
  return { entries: wire.entries, total: wire.total, page: wire.page, pageSize: wire.page_size };
}
