import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { formatDateTime } from '../utils/format';
import { formatCaseReference } from '../utils/masking';
import { ApiErrorState } from './ApiErrorState';
import { ModalDialog } from './ModalDialog';

export function AllocationHistoryDialog({ caseItem, onClose }) {
  const { token } = useAuth();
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
      setError(err.message || 'Could not load allocation history.');
    } finally {
      setLoading(false);
    }
  }, [token, caseId]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  if (!caseItem) return null;

  const caseRef = formatCaseReference(caseId, caseItem.case_reference);

  return (
    <ModalDialog
      open={Boolean(caseItem)}
      title={`Allocation history for ${caseRef}`}
      description="Immutable append-only record of assignments and reassignments."
      onClose={onClose}
      size="lg"
    >
      {loading && (
        <div className="skeleton-stack" role="status" aria-label="Loading allocation history">
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      )}

      {!loading && error && (
        <ApiErrorState
          title="Could not load history"
          message={error}
          onRetry={loadHistory}
        />
      )}

      {!loading && !error && items.length === 0 && (
        <p className="empty-state__body">No allocation entries have been recorded for this case yet.</p>
      )}

      {!loading && !error && items.length > 0 && (
        <ul className="timeline-list">
          {items.map((entry) => (
            <li key={entry.id} className="timeline-item">
              <div className="timeline-item__top">
                <span className="timeline-item__title">
                  Assigned to {entry.agent_username || `Agent #${entry.agent_id}`}
                </span>
                <span className="timeline-item__time num">{formatDateTime(entry.created_at)}</span>
              </div>
              <p className="timeline-item__detail">{entry.reason}</p>
              {entry.allocated_by_username && (
                <span className="timeline-item__time">By {entry.allocated_by_username}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </ModalDialog>
  );
}
