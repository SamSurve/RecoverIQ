import { AlertIcon, RefreshIcon } from './Icons';

export function ApiErrorState({ title = 'Unable to load data', message, onRetry }) {
  return (
    <section className="empty-state" role="alert">
      <div className="notice notice--error notice--full">
        <span className="notice__icon"><AlertIcon size={16} /></span>
        <div className="notice__body">
          <strong className="empty-state__title">{title}</strong>
          <p className="empty-state__body">
            {message || 'Unable to reach the server. Check that the backend API is running and retry.'}
          </p>
        </div>
      </div>
      {typeof onRetry === 'function' && (
        <button type="button" className="btn btn--secondary" onClick={onRetry}>
          <RefreshIcon size={16} />
          <span>Retry</span>
        </button>
      )}
    </section>
  );
}
