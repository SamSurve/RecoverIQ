import { useT } from '../i18n';
import { AlertIcon, CheckCircleIcon, DiamondIcon } from './Icons';

const BAND_CONFIG = {
  HIGH: {
    className: 'risk-badge risk-badge--high',
    labelKey: 'status.riskBand.HIGH',
    Icon: AlertIcon,
  },
  MEDIUM: {
    className: 'risk-badge risk-badge--medium',
    labelKey: 'status.riskBand.MEDIUM',
    Icon: DiamondIcon,
  },
  LOW: {
    className: 'risk-badge risk-badge--low',
    labelKey: 'status.riskBand.LOW',
    Icon: CheckCircleIcon,
  },
};

export function RiskBadge({ band, score }) {
  const { t } = useT();
  const normalized = typeof band === 'string' ? band.toUpperCase() : '';
  const cfg = BAND_CONFIG[normalized] || {
    className: 'risk-badge',
    labelKey: 'status.riskBand.UNSCORED',
    Icon: DiamondIcon,
  };
  const { Icon } = cfg;

  return (
    <span className={cfg.className}>
      <Icon />
      <span>
        {t(cfg.labelKey)}
        {typeof score === 'number' ? ` ${score}` : ''}
      </span>
    </span>
  );
}
