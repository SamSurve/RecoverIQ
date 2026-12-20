import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import enCatalog from './en.json';
import hiCatalog from './hi.json';
import mrCatalog from './mr.json';

export const LANG_STORAGE_KEY = 'recoveriq_lang';

export const SUPPORTED_LANGUAGES = [
  { code: 'en', label: 'English', locale: 'en-IN' },
  { code: 'hi', label: 'हिन्दी', locale: 'hi-IN' },
  { code: 'mr', label: 'मराठी', locale: 'mr-IN' },
];

export const LOCALE_BY_LANG = {
  en: 'en-IN',
  hi: 'hi-IN',
  mr: 'mr-IN',
};

const CATALOGS = {
  en: enCatalog,
  hi: hiCatalog,
  mr: mrCatalog,
};

const warnedMissingKeys = new Set();
let activeLanguage = 'en';

export function resolveLanguage(code) {
  const normalized = String(code || '').trim().toLowerCase().split(/[-_]/)[0];
  return Object.prototype.hasOwnProperty.call(CATALOGS, normalized) ? normalized : null;
}

export function getLocale(lang = activeLanguage) {
  return LOCALE_BY_LANG[lang] || 'en-IN';
}

export function getCatalog(lang) {
  return CATALOGS[resolveLanguage(lang) || 'en'];
}

export function getActiveLanguage() {
  return activeLanguage;
}

export function setActiveLanguage(lang) {
  const resolved = resolveLanguage(lang) || 'en';
  activeLanguage = resolved;
  if (typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.lang = resolved;
  }
  return resolved;
}

export function detectDefaultLanguage() {
  if (typeof window !== 'undefined') {
    try {
      const stored = window.localStorage.getItem(LANG_STORAGE_KEY);
      const fromStorage = resolveLanguage(stored);
      if (fromStorage) return fromStorage;
    } catch {
      // Ignore storage access errors (private browsing, etc.)
    }

    const browserLangs = Array.isArray(window.navigator?.languages) && window.navigator.languages.length
      ? window.navigator.languages
      : [window.navigator?.language];

    for (const candidate of browserLangs) {
      const matched = resolveLanguage(candidate);
      if (matched) return matched;
    }
  }
  return 'en';
}

function getNestedValue(obj, key) {
  if (!obj || !key) return undefined;
  const parts = String(key).split('.');
  let current = obj;
  for (const part of parts) {
    if (current && typeof current === 'object' && Object.prototype.hasOwnProperty.call(current, part)) {
      current = current[part];
    } else {
      return undefined;
    }
  }
  return current;
}

function warnMissingKey(lang, key) {
  if (!import.meta.env?.DEV) return;
  const token = `${lang}:${key}`;
  if (warnedMissingKeys.has(token)) return;
  warnedMissingKeys.add(token);
  console.warn(`[i18n] Missing translation key "${key}" for language "${lang}". Falling back to English.`);
}

export function interpolate(template, params) {
  if (!params || typeof template !== 'string') return template;
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, name) => {
    if (!Object.prototype.hasOwnProperty.call(params, name)) return match;
    const value = params[name];
    return value === null || value === undefined ? '' : String(value);
  });
}

function selectPluralForm(node, count, locale) {
  if (typeof node === 'string') return node;
  if (!node || typeof node !== 'object') return undefined;
  let category = 'other';
  try {
    category = new Intl.PluralRules(locale).select(Number(count));
  } catch {
    category = Number(count) === 1 ? 'one' : 'other';
  }
  return node[category] ?? node.other ?? node.one ?? undefined;
}

export function createTranslator(lang = 'en') {
  const safeLang = resolveLanguage(lang) || 'en';
  const locale = getLocale(safeLang);
  const catalog = CATALOGS[safeLang];
  const fallbackCatalog = CATALOGS.en;

  return function t(key, params) {
    const hasCount = params && typeof params === 'object' && Object.prototype.hasOwnProperty.call(params, 'count');
    let raw = getNestedValue(catalog, key);

    if (raw === undefined) {
      if (safeLang !== 'en') warnMissingKey(safeLang, key);
      raw = getNestedValue(fallbackCatalog, key);
      if (raw === undefined) {
        warnMissingKey('en', key);
        return key;
      }
    }

    if (typeof raw === 'object' && raw !== null) {
      const selected = hasCount ? selectPluralForm(raw, params.count, locale) : (raw.other ?? raw.one);
      if (typeof selected === 'string') {
        return interpolate(selected, params);
      }
      if (safeLang !== 'en') {
        warnMissingKey(safeLang, key);
        const fbRaw = getNestedValue(fallbackCatalog, key);
        const fbSelected = hasCount ? selectPluralForm(fbRaw, params.count, 'en-IN') : fbRaw?.other;
        if (typeof fbSelected === 'string') {
          return interpolate(fbSelected, params);
        }
      }
      return key;
    }

    return interpolate(String(raw), params);
  };
}

export function translateCurrent(key, params) {
  return createTranslator(activeLanguage)(key, params);
}

const defaultTranslator = createTranslator('en');

const DEFAULT_CONTEXT = {
  lang: 'en',
  locale: 'en-IN',
  setLang: () => {},
  t: defaultTranslator,
};

const LanguageContext = createContext(DEFAULT_CONTEXT);

export function LanguageProvider({ initialLang, children }) {
  const [lang, setLangState] = useState(() => {
    const initial = resolveLanguage(initialLang) || detectDefaultLanguage();
    setActiveLanguage(initial);
    return initial;
  });

  useEffect(() => {
    setActiveLanguage(lang);
  }, [lang]);

  const setLang = useCallback((nextLang) => {
    const resolved = resolveLanguage(nextLang) || 'en';
    setActiveLanguage(resolved);
    setLangState(resolved);
    if (typeof window !== 'undefined') {
      try {
        window.localStorage.setItem(LANG_STORAGE_KEY, resolved);
      } catch {
        // Ignore storage errors
      }
    }
  }, []);

  const value = useMemo(() => {
    const locale = getLocale(lang);
    const t = createTranslator(lang);
    return { lang, locale, setLang, t };
  }, [lang, setLang]);

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useT() {
  return useContext(LanguageContext);
}

export function resetMissingKeyWarningsForTest() {
  warnedMissingKeys.clear();
}
