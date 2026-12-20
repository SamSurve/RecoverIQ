import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LanguageSwitcher } from '../components/LanguageSwitcher';
import {
  createTranslator,
  getCatalog,
  LANG_STORAGE_KEY,
  LanguageProvider,
  resetMissingKeyWarningsForTest,
  useT,
} from '../i18n';
import { translateApiError } from '../i18n/errorMap';
import { formatDate, formatInr } from '../utils/format';

function flattenKeys(obj, prefix = '') {
  const keys = [];
  for (const [key, value] of Object.entries(obj)) {
    if (key === '_meta') continue;
    const full = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      keys.push(...flattenKeys(value, full));
    } else {
      keys.push(full);
    }
  }
  return keys;
}

function Harness() {
  const { lang, locale, t } = useT();
  return (
    <div>
      <LanguageSwitcher />
      <p data-testid="lang">{lang}</p>
      <p data-testid="locale">{locale}</p>
      <p data-testid="greeting">{t('pay.hello', { name: 'Ramesh' })}</p>
      <p data-testid="title">{t('nav.worklist')}</p>
    </div>
  );
}

describe('i18n foundation and catalogs', () => {
  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.lang = 'en';
    resetMissingKeyWarningsForTest();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('has exact key parity across en.json, hi.json, and mr.json', () => {
    const enKeys = new Set(flattenKeys(getCatalog('en')));
    const hiKeys = new Set(flattenKeys(getCatalog('hi')));
    const mrKeys = new Set(flattenKeys(getCatalog('mr')));

    const missingInHi = [...enKeys].filter((k) => !hiKeys.has(k));
    const extraInHi = [...hiKeys].filter((k) => !enKeys.has(k));
    const missingInMr = [...enKeys].filter((k) => !mrKeys.has(k));
    const extraInMr = [...mrKeys].filter((k) => !enKeys.has(k));

    expect(missingInHi, `Missing in hi.json: ${missingInHi.join(', ')}`).toEqual([]);
    expect(extraInHi, `Extra in hi.json: ${extraInHi.join(', ')}`).toEqual([]);
    expect(missingInMr, `Missing in mr.json: ${missingInMr.join(', ')}`).toEqual([]);
    expect(extraInMr, `Extra in mr.json: ${extraInMr.join(', ')}`).toEqual([]);
  });

  it('interpolates parameters and handles plurals for English, Hindi, and Marathi', () => {
    const tEn = createTranslator('en');
    const tHi = createTranslator('hi');
    const tMr = createTranslator('mr');

    expect(tEn('pay.hello', { name: 'Sneha' })).toBe('Hello Sneha');
    expect(tHi('pay.hello', { name: 'Sneha' })).toBe('नमस्ते Sneha');
    expect(tMr('pay.hello', { name: 'Sneha' })).toBe('नमस्कार Sneha');

    expect(tEn('common.caseCount', { count: 1 })).toBe('1 case');
    expect(tEn('common.caseCount', { count: 5 })).toBe('5 cases');
    expect(tEn('agent.daysPastDue', { count: 1 })).toBe('1 day past due');
    expect(tEn('agent.daysPastDue', { count: 92 })).toBe('92 days past due');
    expect(tHi('agent.daysPastDue', { count: 92 })).toBe('92 दिन देय तिथि से बीते');
    expect(tMr('common.noteCount', { count: 1 })).toBe('1 नोंद');
    expect(tMr('common.noteCount', { count: 4 })).toBe('4 नोंदी');
  });

  it('falls back to English for missing keys and warns in dev', () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const tHi = createTranslator('hi');
    expect(tHi('does.not.exist')).toBe('does.not.exist');
    expect(warnSpy).toHaveBeenCalled();
  });

  it('switches language immediately, persists code only in localStorage, and sets html lang', () => {
    render(
      <LanguageProvider initialLang="en">
        <Harness />
      </LanguageProvider>,
    );

    expect(document.documentElement.lang).toBe('en');
    expect(screen.getByTestId('title')).toHaveTextContent('Worklist');

    fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'hi' } });
    expect(document.documentElement.lang).toBe('hi');
    expect(window.localStorage.getItem(LANG_STORAGE_KEY)).toBe('hi');
    expect(screen.getByTestId('locale')).toHaveTextContent('hi-IN');
    expect(screen.getByTestId('title')).toHaveTextContent('कार्यसूची');

    fireEvent.change(screen.getByLabelText('भाषा'), { target: { value: 'mr' } });
    expect(document.documentElement.lang).toBe('mr');
    expect(window.localStorage.getItem(LANG_STORAGE_KEY)).toBe('mr');
    expect(screen.getByTestId('locale')).toHaveTextContent('mr-IN');
    expect(screen.getByTestId('greeting')).toHaveTextContent('नमस्कार Ramesh');
  });

  it('marks Hindi and Marathi catalogs as AI-drafted pending native review', () => {
    expect(getCatalog('hi')._meta.status).toBe('draft');
    expect(getCatalog('hi')._meta.note).toMatch(/native speaker/i);
    expect(getCatalog('mr')._meta.status).toBe('draft');
    expect(getCatalog('mr')._meta.note).toMatch(/native speaker/i);
  });

  it('maps API errors safely without leaking raw server details', () => {
    const tEn = createTranslator('en');
    const leaked = translateApiError({ status: 500, message: 'SQLite traceback at line 99' }, tEn);
    expect(leaked).not.toMatch(/SQLite|traceback/i);
    expect(translateApiError({ status: 401, message: 'x' }, tEn)).toBe(tEn('errors.unauthorized'));
    expect(translateApiError({ status: 423, message: 'locked' }, tEn)).toBe(tEn('auth.accountLocked'));
  });

  it('formats INR and dates with Intl locales en-IN, hi-IN, and mr-IN', () => {
    expect(formatInr(48000, 'en')).toContain('48,000');
    expect(formatInr(48000, 'hi')).toContain('48,000');
    expect(formatInr(48000, 'mr')).toContain('48,000');
    expect(formatDate('2026-12-19', 'en')).toMatch(/19/);
    expect(formatDate('2026-12-19', 'hi')).toMatch(/19/);
    expect(formatDate('2026-12-19', 'mr')).toMatch(/19/);
  });
});
