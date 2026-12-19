import { AlertIcon, CheckCircleIcon, DiamondIcon } from './Icons';

const BAND_CONFIG = {
  HIGH: {
    className: 'risk-badge risk-badge--high',
    label: 'High risk',
    Icon: AlertIcon,
  },
  MEDIUM: {
    className: 'risk-badge risk-badge--medium',
    label: 'Medium risk',
    Icon: DiamondIcon,
  },
  LOW: {
    className: 'risk-badge risk-badge--low',
    label: 'Low risk',
    Icon: CheckCircleIcon,
  },
};

export function RiskBadge({ band, score }) {
  const normalized = typeof band === 'string' ? band.toUpperCase() : '';
  const cfg = BAND_CONFIG[normalized] || {
    className: 'risk-badge',
    label: 'Unscored',
    Icon: DiamondIcon,
  };
  const { Icon } = cfg;

  return (
    <span className={cfg.className}>
      <Icon />
      <span>
        {cfg.label}
        {typeof score === 'number' ? ` ${score}` : ''}
      </span>
    </span>
  );
}
