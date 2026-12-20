import { describe, expect, it } from 'vitest';
import { maskAccount } from '../utils/masking';

describe('maskAccount', () => {
  it('keeps only the last 4 alphanumeric characters without double hyphens', () => {
    expect(maskAccount('DEMO-M9B-H12')).toBe('XXXX-BH12');
    expect(maskAccount('DEMO-ACC-0001')).toBe('XXXX-0001');
    expect(maskAccount('DEMO-12')).toBe('XXXX-MO12');
    expect(maskAccount('A-B')).toBe('XXXX-AB');
    expect(maskAccount('12')).toBe('XXXX-12');
    expect(maskAccount('XXXX-BH12')).toBe('XXXX-BH12');
    expect(maskAccount('---')).toBe('XXXX');
    expect(maskAccount('')).toBe('XXXX');
    expect(maskAccount(null)).toBe('XXXX');
  });
});
