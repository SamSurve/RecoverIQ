import { useT } from '../i18n';
import {
  formatAttemptStatus,
  formatCaseChannel,
  formatDisputeStatus,
  formatPriorityLabel,
  formatPromiseStatus,
  formatSentimentLabel,
  formatStatus,
  formatSuggestionStatus,
  formatUnassignedReason,
} from '../utils/format';
import {
  AlertIcon,
  BanIcon,
  CalendarIcon,
  CheckCircleIcon,
  ClockIcon,
  DiamondIcon,
  FlagIcon,
  GlobeIcon,
  MapPinIcon,
  MinusCircleIcon,
  SlidersIcon,
  XCircleIcon,
} from './Icons';

export function StatusChip({ status }) {
  if (status === 'PAID' || status === 'CLOSED') {
    return (
      <span className="status-chip status-chip--success">
        <CheckCircleIcon size={12} />
        <span>{formatStatus(status)}</span>
      </span>
    );
  }
  if (status === 'PROMISE_MADE') {
    return (
      <span className="status-chip status-chip--accent">
        <CalendarIcon size={12} />
        <span>{formatStatus(status)}</span>
      </span>
    );
  }
  if (status === 'DISPUTED') {
    return (
      <span className="status-chip status-chip--warning">
        <FlagIcon size={12} />
        <span>{formatStatus(status)}</span>
      </span>
    );
  }
  return <span className="status-chip">{formatStatus(status)}</span>;
}

export function EscalationChip({ nextAction }) {
  const { t } = useT();
  if (nextAction !== 'ESCALATED_TO_MANAGER') return null;
  return (
    <span className="status-chip status-chip--error">
      <AlertIcon size={12} />
      <span>{t('common.escalated')}</span>
    </span>
  );
}

export function PromiseStatusChip({ status }) {
  if (status === 'OPEN') {
    return (
      <span className="status-chip status-chip--accent">
        <ClockIcon size={12} />
        <span>{formatPromiseStatus(status)}</span>
      </span>
    );
  }
  if (status === 'KEPT') {
    return (
      <span className="status-chip status-chip--success">
        <CheckCircleIcon size={12} />
        <span>{formatPromiseStatus(status)}</span>
      </span>
    );
  }
  if (status === 'BROKEN') {
    return (
      <span className="status-chip status-chip--error">
        <AlertIcon size={12} />
        <span>{formatPromiseStatus(status)}</span>
      </span>
    );
  }
  if (status === 'CANCELLED') {
    return (
      <span className="status-chip">
        <XCircleIcon size={12} />
        <span>{formatPromiseStatus(status)}</span>
      </span>
    );
  }
  return <span className="status-chip">{formatPromiseStatus(status)}</span>;
}

export function DisputeStatusChip({ status }) {
  if (status === 'OPEN' || status === 'IN_REVIEW') {
    return (
      <span className="status-chip status-chip--warning">
        <FlagIcon size={12} />
        <span>{formatDisputeStatus(status)}</span>
      </span>
    );
  }
  if (status === 'RESOLVED') {
    return (
      <span className="status-chip status-chip--success">
        <CheckCircleIcon size={12} />
        <span>{formatDisputeStatus(status)}</span>
      </span>
    );
  }
  if (status === 'REJECTED') {
    return (
      <span className="status-chip">
        <XCircleIcon size={12} />
        <span>{formatDisputeStatus(status)}</span>
      </span>
    );
  }
  return <span className="status-chip">{formatDisputeStatus(status)}</span>;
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
  if (status === 'SKIPPED') {
    return (
      <span className="status-chip">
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

export function ChannelChip({ channel }) {
  if (channel === 'FIELD') {
    return (
      <span className="status-chip status-chip--accent">
        <MapPinIcon size={12} />
        <span>{formatCaseChannel(channel)}</span>
      </span>
    );
  }
  if (channel === 'DIGITAL') {
    return (
      <span className="status-chip">
        <GlobeIcon size={12} />
        <span>{formatCaseChannel(channel)}</span>
      </span>
    );
  }
  return (
    <span className="status-chip">
      <ClockIcon size={12} />
      <span>{formatCaseChannel(channel)}</span>
    </span>
  );
}

export function UnassignedReasonChip({ reason }) {
  if (reason === 'NO_AGENT_FOR_PIN') {
    return (
      <span className="status-chip status-chip--error">
        <AlertIcon size={12} />
        <span>{formatUnassignedReason(reason)}</span>
      </span>
    );
  }
  if (reason === 'AGENTS_AT_CAPACITY') {
    return (
      <span className="status-chip status-chip--warning">
        <ClockIcon size={12} />
        <span>{formatUnassignedReason(reason)}</span>
      </span>
    );
  }
  return (
    <span className="status-chip status-chip--accent">
      <CheckCircleIcon size={12} />
      <span>{formatUnassignedReason(reason)}</span>
    </span>
  );
}

export function SentimentChip({ sentiment }) {
  const value = String(sentiment || '').toUpperCase();
  if (value === 'POSITIVE') {
    return (
      <span className="status-chip status-chip--success">
        <CheckCircleIcon size={12} />
        <span>{formatSentimentLabel(value)}</span>
      </span>
    );
  }
  if (value === 'NEGATIVE') {
    return (
      <span className="status-chip status-chip--error">
        <AlertIcon size={12} />
        <span>{formatSentimentLabel(value)}</span>
      </span>
    );
  }
  if (value === 'MIXED') {
    return (
      <span className="status-chip status-chip--warning">
        <DiamondIcon size={11} />
        <span>{formatSentimentLabel(value)}</span>
      </span>
    );
  }
  return (
    <span className="status-chip">
      <MinusCircleIcon size={12} />
      <span>{formatSentimentLabel(value || 'NEUTRAL')}</span>
    </span>
  );
}

export function OverrideChip({ activeOverride }) {
  const { t } = useT();
  if (!activeOverride || !activeOverride.active) return null;
  return (
    <span className="status-chip status-chip--warning">
      <SlidersIcon size={12} />
      <span>{t('common.managerOverride')}</span>
    </span>
  );
}

export function SuggestionStatusChip({ status }) {
  const value = String(status || '').toUpperCase();
  if (value === 'APPROVED') {
    return (
      <span className="status-chip status-chip--success">
        <CheckCircleIcon size={12} />
        <span>{formatSuggestionStatus(value)}</span>
      </span>
    );
  }
  if (value === 'REJECTED') {
    return (
      <span className="status-chip status-chip--error">
        <XCircleIcon size={12} />
        <span>{formatSuggestionStatus(value)}</span>
      </span>
    );
  }
  return (
    <span className="status-chip status-chip--warning">
      <ClockIcon size={12} />
      <span>{formatSuggestionStatus(value || 'PENDING')}</span>
    </span>
  );
}

export function NextActionPriorityChip({ priority }) {
  const value = String(priority || '').toUpperCase();
  if (value === 'HIGH') {
    return (
      <span className="status-chip status-chip--error">
        <AlertIcon size={12} />
        <span>{formatPriorityLabel(value)}</span>
      </span>
    );
  }
  if (value === 'MEDIUM') {
    return (
      <span className="status-chip status-chip--warning">
        <DiamondIcon size={11} />
        <span>{formatPriorityLabel(value)}</span>
      </span>
    );
  }
  return (
    <span className="status-chip">
      <ClockIcon size={12} />
      <span>{formatPriorityLabel(value || 'LOW')}</span>
    </span>
  );
}
