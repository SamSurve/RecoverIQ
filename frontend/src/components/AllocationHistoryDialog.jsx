import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useT } from '../i18n';
import { formatDateTime } from '../utils/format';
import { formatCaseReference } from '../utils/masking';
import { ApiErrorState } from './ApiErrorState';
import { ModalDialog } from './ModalDialog';

export function AllocationHistoryDialog({ caseItem, onClose }) {
  const { token } = useAuth();
  const { t } = useT();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [items, setItems] = useState([]);

  const caseId = caseItem?.case_id ?? caseItem?.id;

  const loadHistory = useCallback(async () => {
    if (!token || !caseId) return;
    setLoading(true);
    setError('');
    try {
      const response = await managerApi.getCaseAllocations(token, caseId);
      setItems(response?.items || []);
    } catch (err) {
      setError(err.message || t('allocation.historyDialog.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, caseId, t]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  if (!caseItem) return null;

  const caseRef = formatCaseReference(caseId, caseItem.case_reference);

  return (
    <ModalDialog
      open={Boolean(caseItem)}
      title={t('allocation.historyDialog.title', { ref: caseRef })}
      description={t('allocation.historyDialog.description')}
      onClose={onClose}
      size="lg"
    >
      {loading && (
        <div className="skeleton-stack" role="status" aria-label={t('allocation.historyDialog.loadingAria')}>
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      )}

      {!loading && error && (
        <ApiErrorState
          title={t('allocation.historyDialog.loadErrorTitle')}
          message={error}
          onRetry={loadHistory}
        />
      )}

      {!loading && !error && items.length === 0 && (
        <p className="empty-state__body">{t('allocation.historyDialog.empty')}</p>
      )}

      {!loading && !error && items.length > 0 && (
        <ul className="timeline-list">
          {items.map((entry) => (
            <li key={entry.id} className="timeline-item">
              <div className="timeline-item__top">
                <span className="timeline-item__title">
                  {t('allocation.historyDialog.assignedTo', {
                    agent: entry.agent_username || `#${entry.agent_id}`,
                  })}
                </span>
                <span className="timeline-item__time num">{formatDateTime(entry.created_at)}</span>
              </div>
              <p className="timeline-item__detail">{entry.reason}</p>
              {entry.allocated_by_username && (
                <span className="timeline-item__time">
                  {t('allocation.historyDialog.by', { actor: entry.allocated_by_username })}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </ModalDialog>
  );
}
