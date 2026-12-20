import { useT } from '../i18n';
import { NextActionPriorityChip } from './StatusChip';

export function NextActionsList({
  suggestions = [],
  disclaimer,
  headingId = 'next-actions-heading',
  headingLevel = 'h3',
}) {
  const { t } = useT();
  const displayDisclaimer = disclaimer || t('nextActions.defaultDisclaimer');

  return (
    <section className="detail-section" aria-labelledby={headingId}>
      {headingLevel === 'h2' ? (
        <h2 id={headingId} className="section-heading">
          {t('nextActions.heading')}
        </h2>
      ) : (
        <h3 id={headingId} className="section-heading">
          {t('nextActions.heading')}
        </h3>
      )}
      {suggestions.length === 0 ? (
        <p className="detail-sub">{t('nextActions.empty')}</p>
      ) : (
        <ul className="history-list">
          {suggestions.map((item) => (
            <li key={item.rule_id} className="history-item">
              <div className="timeline-item__top">
                <span className="timeline-item__title">{item.action}</span>
                <NextActionPriorityChip priority={item.priority} />
              </div>
              <p className="timeline-item__detail">{item.reason}</p>
            </li>
          ))}
        </ul>
      )}
      <p className="detail-sub">{displayDisclaimer}</p>
    </section>
  );
}
