import { useEffect, useRef } from 'react';
import { useT } from '../i18n';
import { CloseIcon } from './Icons';

export function ModalDialog({
  open,
  title,
  description,
  onClose,
  children,
  busy = false,
  size = 'md',
}) {
  const { t } = useT();
  const panelRef = useRef(null);
  const titleId = `modal-title-${String(title || 'dialog').toLowerCase().replace(/[^a-z0-9]+/g, '-')}`;

  useEffect(() => {
    if (!open) return undefined;
    const previouslyFocused = document.activeElement;
    const panel = panelRef.current;
    if (panel) {
      const firstFocusable = panel.querySelector(
        'input:not(:disabled), select:not(:disabled), textarea:not(:disabled), button:not(:disabled)',
      );
      if (firstFocusable && typeof firstFocusable.focus === 'function') {
        firstFocusable.focus();
      } else if (typeof panel.focus === 'function') {
        panel.focus();
      }
    }

    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !busy && typeof onClose === 'function') {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      if (previouslyFocused && typeof previouslyFocused.focus === 'function') {
        previouslyFocused.focus();
      }
    };
  }, [open, busy, onClose]);

  if (!open) return null;

  const handleBackdropClick = (event) => {
    if (event.target === event.currentTarget && !busy && typeof onClose === 'function') {
      onClose();
    }
  };

  return (
    <div className="modal-backdrop" onClick={handleBackdropClick}>
      <div
        ref={panelRef}
        className={`modal-panel ${size === 'lg' ? 'modal-panel--lg' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
      >
        <div className="modal-header">
          <div className="modal-header__text">
            <h2 id={titleId} className="modal-title">{title}</h2>
            {description && <p className="modal-subtitle">{description}</p>}
          </div>
          <button
            type="button"
            className="icon-btn"
            aria-label={t('modal.closeDialog')}
            onClick={onClose}
            disabled={busy}
          >
            <CloseIcon size={18} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  );
}
