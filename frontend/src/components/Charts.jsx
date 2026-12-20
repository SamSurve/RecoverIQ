import { useT } from '../i18n';
import { formatInr, pluralize } from '../utils/format';

export function AgeingBarChart({ buckets = [] }) {
  const { t, lang } = useT();
  const safeBuckets = buckets.length > 0 ? buckets : [];
  const maxAmount = Math.max(
    1,
    ...safeBuckets.map((b) => Number(b.overdue_amount) || 0),
  );
  const svgWidth = 560;
  const svgHeight = 200;
  const padLeft = 56;
  const padRight = 16;
  const padTop = 16;
  const padBottom = 36;
  const plotW = svgWidth - padLeft - padRight;
  const plotH = svgHeight - padTop - padBottom;
  const barSlot = safeBuckets.length > 0 ? plotW / safeBuckets.length : plotW;
  const barW = Math.min(28, Math.max(14, barSlot * 0.48));
  const ticks = [0, 0.5, 1];

  return (
    <div className="chart-wrap">
      <svg
        className="chart-svg"
        viewBox={`0 0 ${svgWidth} ${svgHeight}`}
        role="img"
        aria-label={t('charts.ageingAria')}
      >
        {ticks.map((ratio) => {
          const y = padTop + plotH - plotH * ratio;
          const labelVal = Math.round(maxAmount * ratio);
          return (
            <g key={ratio}>
              <line
                x1={padLeft}
                y1={y}
                x2={svgWidth - padRight}
                y2={y}
                className="chart-gridline"
              />
              <text
                x={padLeft - 8}
                y={y + 4}
                textAnchor="end"
                className="chart-axis-text"
              >
                {labelVal >= 1000 ? `${Math.round(labelVal / 1000)}k` : labelVal}
              </text>
            </g>
          );
        })}

        {safeBuckets.map((item, idx) => {
          const value = Number(item.overdue_amount) || 0;
          const barH = maxAmount > 0 ? (value / maxAmount) * plotH : 0;
          const cx = padLeft + barSlot * idx + barSlot / 2;
          const x = cx - barW / 2;
          const y = padTop + plotH - barH;
          return (
            <g key={item.bucket}>
              <rect
                x={x}
                y={y}
                width={barW}
                height={Math.max(0, barH)}
                rx={2}
                ry={2}
                className="chart-bar"
              >
                <title>
                  DPD {item.bucket}: {pluralize(item.count, 'case')}, {formatInr(value)}
                </title>
              </rect>
              <text
                x={cx}
                y={svgHeight - 12}
                textAnchor="middle"
                className="chart-axis-text"
              >
                {item.bucket}
              </text>
            </g>
          );
        })}
      </svg>

      <div className="table-scroll">
        <table className="data-table data-table--compact">
          <thead>
            <tr>
              <th scope="col">{t('charts.dpdBucket')}</th>
              <th scope="col" className="data-table__num">{t('charts.cases')}</th>
              <th scope="col" className="data-table__num">{t('charts.overdueAmount')}</th>
            </tr>
          </thead>
          <tbody>
            {safeBuckets.map((item) => (
              <tr key={item.bucket}>
                <td className="num">{item.bucket}</td>
                <td className="data-table__num">{item.count}</td>
                <td className="data-table__num">{formatInr(item.overdue_amount, lang)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function BreakdownBarList({ items = [], total = 0, label = 'Breakdown' }) {
  const safeTotal = Math.max(
    Number(total) || 0,
    items.reduce((sum, item) => sum + (Number(item.count) || 0), 0),
  );

  return (
    <ul className="breakdown-list" aria-label={label}>
      {items.map((item) => {
        const count = Number(item.count) || 0;
        const pct = safeTotal > 0 ? (count / safeTotal) * 100 : 0;
        const barClass = item.tone ? `breakdown-fill breakdown-fill--${item.tone}` : 'breakdown-fill';
        return (
          <li key={item.key} className="breakdown-row">
            <div className="breakdown-row__head">
              <span className="breakdown-row__label">{item.label}</span>
              <span className="breakdown-row__value num">
                {count} ({pct.toFixed(0)}%)
              </span>
            </div>
            <div className="workload-track" aria-hidden="true">
              <div className={barClass} style={{ width: `${Math.max(0, Math.min(100, pct))}%` }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
