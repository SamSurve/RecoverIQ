import { formatAttemptStatus, formatStatus } from '../utils/format';
import { AlertIcon, BanIcon, CheckCircleIcon, ClockIcon } from './Icons';

export function StatusChip({ status }) {
  if (status === 'PAID' || status === 'CLOSED') {
    return (
      <span className="status-chip status-chip--success">
        <CheckCircleIcon size={12} />
        <span>{formatStatus(status)}</span>
      </span>
    );
  }
  return <span className="status-chip">{formatStatus(status)}</span>;
}

export function AttemptStatusChip({ status }) {
  if (status === 'SENT') {
    return (
      <span className="status-chip status-chip--success">
        <CheckCircleIcon size={12} />
        <span>{formatAttemptStatus(status)}</span>
      </span>
    );
  }
  if (status === 'BLOCKED_QUIET_HOURS') {
    return (
      <span className="status-chip status-chip--warning">
        <ClockIcon size={12} />
        <span>{formatAttemptStatus(status)}</span>
      </span>
    );
  }
  if (status === 'BLOCKED_FREQUENCY_CAP') {
    return (
      <span className="status-chip status-chip--warning">
        <BanIcon size={12} />
        <span>{formatAttemptStatus(status)}</span>
      </span>
    );
  }
  if (status === 'FAILED') {
    return (
      <span className="status-chip status-chip--error">
        <AlertIcon size={12} />
        <span>{formatAttemptStatus(status)}</span>
      </span>
    );
  }
  return <span className="status-chip">{formatAttemptStatus(status)}</span>;
}
