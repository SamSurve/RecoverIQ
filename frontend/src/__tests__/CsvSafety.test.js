import { describe, expect, it } from 'vitest';
import { csvEscape, neutralizeCsvCell } from '../utils/csv';

describe('CSV export formula neutralisation', () => {
  it('prefixes cells starting with =, +, -, or @ with a single quote', () => {
    expect(neutralizeCsvCell('=SUM(A1:A2)')).toBe("'=SUM(A1:A2)");
    expect(neutralizeCsvCell('+1+2')).toBe("'+1+2");
    expect(neutralizeCsvCell('-100')).toBe("'-100");
    expect(neutralizeCsvCell('@cmd')).toBe("'@cmd");
    expect(neutralizeCsvCell('Normal text')).toBe('Normal text');
    expect(neutralizeCsvCell('14')).toBe('14');
    expect(neutralizeCsvCell('')).toBe('');
    expect(neutralizeCsvCell(null)).toBe('');
  });

  it('escapes commas, quotes, and newlines after neutralising formulas', () => {
    expect(csvEscape('=CMD("a","b")')).toBe('"\'=CMD(""a"",""b"")"');
    expect(csvEscape('+hello, world')).toBe('"\'+hello, world"');
    expect(csvEscape('-line1\nline2')).toBe('"\'-line1\nline2"');
    expect(csvEscape('@mention')).toBe("'@mention");
    expect(csvEscape('Safe reason')).toBe('Safe reason');
  });
});
