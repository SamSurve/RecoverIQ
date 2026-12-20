import { NextActionPriorityChip } from './StatusChip';

export function NextActionsList({
  suggestions = [],
  disclaimer = 'Suggestions are rule-based hints only. No automated action is taken.',
  headingId = 'next-actions-heading',
  headingLevel = 'h3',
}) {
  return (
    <section className="detail-section" aria-labelledby={headingId}>
      {headingLevel === 'h2' ? (
        <h2 id={headingId} className="section-heading">
          Next best actions
        </h2>
      ) : (
        <h3 id={headingId} className="section-heading">
          Next best actions
        </h3>
      )}
      {suggestions.length === 0 ? (
        <p className="detail-sub">No follow-up suggestions for this case right now.</p>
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
      <p className="detail-sub">{disclaimer}</p>
    </section>
  );
}
