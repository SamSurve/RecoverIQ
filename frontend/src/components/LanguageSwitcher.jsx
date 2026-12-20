import { SUPPORTED_LANGUAGES, useT } from '../i18n';

export function LanguageSwitcher({ compact = false, id = 'lang-switcher' }) {
  const { lang, setLang, t } = useT();

  return (
    <div className={`lang-switch ${compact ? 'lang-switch--compact' : ''}`}>
      <label htmlFor={id} className="sr-only">{t('common.language')}</label>
      <select
        id={id}
        className="lang-switch__select"
        value={lang}
        aria-label={t('common.language')}
        onChange={(e) => setLang(e.target.value)}
      >
        {SUPPORTED_LANGUAGES.map((opt) => (
          <option key={opt.code} value={opt.code} lang={opt.code}>
            {opt.label}
          </option>
        ))}
      </select>
    </div>
  );
}
