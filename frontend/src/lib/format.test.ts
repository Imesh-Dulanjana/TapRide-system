import { describe, expect, it } from 'vitest';
import { dateOnly, rs, titleCase } from './format';

describe('rs (money format)', () => {
  it('shows rupees with two decimals', () => {
    expect(rs(1250)).toBe('Rs. 1,250.00');
  });

  it('can drop the decimals', () => {
    expect(rs(1250.4, false)).toBe('Rs. 1,250');
  });

  it('shows a dash when there is no amount', () => {
    expect(rs(null)).toBe('—');
    expect(rs(undefined)).toBe('—');
    expect(rs(Number.NaN)).toBe('—');
  });
});

describe('dateOnly', () => {
  it('formats a plain date in Sri Lanka time', () => {
    expect(dateOnly('2026-12-06')).toBe('06 Dec 2026');
  });

  it('returns a dash for an empty value', () => {
    expect(dateOnly(null)).toBe('—');
  });
});

describe('titleCase', () => {
  it('turns snake_case into words', () => {
    expect(titleCase('in_progress')).toBe('In Progress');
  });
});
