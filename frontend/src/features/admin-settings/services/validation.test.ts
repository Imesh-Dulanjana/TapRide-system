import { describe, expect, it } from 'vitest';
import { CURRENCIES, LANGUAGES, TIME_ZONES } from '../data/options';
import type { GeneralSettings } from '../types';
import { SYSTEM_NAME_MAX_LENGTH, validateGeneralSettings } from './validation';

function validSettings(): GeneralSettings {
  return {
    systemName: 'TapRide',
    timeZone: TIME_ZONES[0].value,
    currency: CURRENCIES[0].value,
    language: LANGUAGES[0].value,
  };
}

describe('validateGeneralSettings', () => {
  it('accepts valid settings', () => {
    expect(validateGeneralSettings(validSettings())).toEqual({});
  });

  it('requires a system name', () => {
    const errors = validateGeneralSettings({ ...validSettings(), systemName: '   ' });
    expect(errors.systemName).toBe('System name is required.');
  });

  it('rejects a system name that is too long', () => {
    const errors = validateGeneralSettings({ ...validSettings(), systemName: 'x'.repeat(SYSTEM_NAME_MAX_LENGTH + 1) });
    expect(errors.systemName).toMatch(/characters or fewer/);
  });

  it('rejects values that are not in the lists', () => {
    const errors = validateGeneralSettings({ ...validSettings(), timeZone: 'Mars/Base', currency: 'XYZ', language: 'xx' });
    expect(Object.keys(errors).sort()).toEqual(['currency', 'language', 'timeZone']);
  });
});
