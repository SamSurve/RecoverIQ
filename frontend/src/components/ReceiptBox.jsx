import { useT } from '../i18n';
import { formatDateTime, formatInr, formatStatus } from '../utils/format';
import { ReceiptIcon } from './Icons';

export function ReceiptBox({ receipt }) {
  const { t, lang } = useT();
  if (!receipt) return null;

  return (
    <div className="receipt-box" role="region" aria-label={t('receipt.heading')}>
      <div className="receipt-heading">
        <ReceiptIcon size={18} />
        <span>{t('receipt.heading')}</span>
      </div>
      <p className="pay-meta">{receipt.label || t('receipt.defaultLabel')}</p>
      <dl className="kv-list">
        <div className="kv-item kv-item--wide">
          <dt>{t('receipt.receiptNumber')}</dt>
          <dd className="num">{receipt.receipt_number}</dd>
        </div>
        <div className="kv-item">
          <dt>{t('receipt.account')}</dt>
          <dd className="num">{receipt.masked_account}</dd>
        </div>
        <div className="kv-item">
          <dt>{t('receipt.amountPaid')}</dt>
          <dd className="num">{formatInr(receipt.amount, lang)}</dd>
        </div>
        <div className="kv-item">
          <dt>{t('receipt.confirmedAt')}</dt>
          <dd className="num">{formatDateTime(receipt.confirmed_at, lang)}</dd>
        </div>
        <div className="kv-item">
          <dt>{t('receipt.caseStatus')}</dt>
          <dd>{formatStatus(receipt.case_status)}</dd>
        </div>
      </dl>
    </div>
  );
}
