import { useT } from '../i18n';
import { formatDateTime } from '../utils/format';
import { WifiOffIcon } from './Icons';

export function OfflineBanner({ savedAt, message }) {
  const { t, lang } = useT();
  const formattedTime = savedAt ? formatDateTime(savedAt, lang) : '';
  const text =
    message ||
    (formattedTime
      ? t('offline.bannerWithTime', { time: formattedTime })
      : t('offline.bannerDefault'));

  return (
    <div className="notice notice--warning offline-banner" role="status" aria-live="polite">
      <span className="notice__icon">
        <WifiOffIcon size={16} />
      </span>
      <span>{text}</span>
    </div>
  );
}
