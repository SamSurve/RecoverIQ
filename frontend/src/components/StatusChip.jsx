import { formatStatus } from '../utils/format';

export function StatusChip({ status }) {
  return <span className="status-chip">{formatStatus(status)}</span>;
}
