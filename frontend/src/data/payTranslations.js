/**
 * Public payment page language helpers.
 * Shares the main i18n JSON catalogs (`src/i18n/en.json`, `hi.json`, `mr.json`)
 * under the `pay.*` namespace.
 * NOTE: Hindi and Marathi translations are drafted for demo, must be reviewed
 * by a native speaker before use with real borrowers.
 */
import { createTranslator, resolveLanguage, SUPPORTED_LANGUAGES } from '../i18n';

export const PAY_LANGUAGE_OPTIONS = SUPPORTED_LANGUAGES.map((opt) => ({
  value: opt.code,
  label: opt.label,
}));

export function resolvePayLanguage(code) {
  return resolveLanguage(code) || 'en';
}

export function getPayTranslator(code) {
  return createTranslator(resolvePayLanguage(code));
}
