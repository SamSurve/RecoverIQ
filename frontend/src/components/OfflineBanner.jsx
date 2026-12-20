import { formatDateTime } from '../utils/format';
import { WifiOffIcon } from './Icons';

export function OfflineBanner({ savedAt, message }) {
  const formattedTime = savedAt ? formatDateTime(savedAt) : '';
  const text =
    message ||
    (formattedTime
      ? `You are offline. Showing saved data from ${formattedTime}.`
      : 'You are offline. Showing saved data from this device.');

  return (
    <div className="notice notice--warning offline-banner" role="status" aria-live="polite">
      <span className="notice__icon">
        <WifiOffIcon size={16} />
      </span>
      <span>{text}</span>
    </div>
  );
}
