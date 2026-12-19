import { formatDateTime, formatInr, formatStatus } from '../utils/format';
import { ReceiptIcon } from './Icons';

export function ReceiptBox({ receipt }) {
  if (!receipt) return null;

  return (
    <div className="receipt-box" role="region" aria-label="Payment receipt">
      <div className="receipt-heading">
        <ReceiptIcon size={18} />
        <span>Payment receipt</span>
      </div>
      <p className="pay-meta">{receipt.label || 'MOCK RECEIPT - Demo payment, no real money'}</p>
      <dl className="kv-list">
        <div className="kv-item kv-item--wide">
          <dt>Receipt number</dt>
          <dd className="num">{receipt.receipt_number}</dd>
        </div>
        <div className="kv-item">
          <dt>Account</dt>
          <dd className="num">{receipt.masked_account}</dd>
        </div>
        <div className="kv-item">
          <dt>Amount paid</dt>
          <dd className="num">{formatInr(receipt.amount)}</dd>
        </div>
        <div className="kv-item">
          <dt>Confirmed at</dt>
          <dd className="num">{formatDateTime(receipt.confirmed_at)}</dd>
        </div>
        <div className="kv-item">
          <dt>Case status</dt>
          <dd>{formatStatus(receipt.case_status)}</dd>
        </div>
      </dl>
    </div>
  );
}
