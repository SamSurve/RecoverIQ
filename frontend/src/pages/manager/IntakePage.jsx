import { useRef, useState } from 'react';
import { managerApi } from '../../api/client';
import {
  AlertIcon,
  CheckCircleIcon,
  DownloadIcon,
  UploadIcon,
} from '../../components/Icons';
import { useAuth } from '../../context/AuthContext';
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import { maskAccount } from '../../utils/masking';

const MAX_CSV_BYTES = 5 * 1024 * 1024;

const CSV_COLUMNS = [
  { name: 'account_number', note: 'Unique loan account ID (duplicates update and re-score).' },
  { name: 'full_name', note: 'Borrower full name (masked in manager views).' },
  { name: 'phone', note: '10-digit Indian phone number (optional +91 prefix).' },
  { name: 'email', note: 'Optional email address.' },
  { name: 'address', note: 'Optional street address (never shown in manager UI).' },
  { name: 'city', note: 'City name.' },
  { name: 'state', note: 'State name.' },
  { name: 'pin_code', note: '6-digit postal code used for agent matching.' },
  { name: 'preferred_language', note: 'Language code: en, hi, or mr.' },
  { name: 'loan_amount', note: 'Total loan principal (non-negative number).' },
  { name: 'emi_amount', note: 'Monthly installment amount.' },
  { name: 'overdue_amount', note: 'Current overdue balance in INR.' },
  { name: 'missed_emis', note: 'Whole number of missed EMIs.' },
  { name: 'dpd', note: 'Days past due (whole number).' },
  { name: 'last_payment_date', note: 'YYYY-MM-DD or blank.' },
  { name: 'broken_promises', note: 'Prior broken promise count (never lowered on re-intake).' },
];

const SAMPLE_CSV_TEMPLATE = [
  CSV_COLUMNS.map((c) => c.name).join(','),
  'DEMO-SAMPLE-0001,Asha Kulkarni,9800001122,asha@demo.invalid,10 Sample Road,Pune,Maharashtra,411030,mr,200000,10000,30000,3,65,2026-10-01,0',
].join('\n');

function csvEscape(value) {
  const str = String(value ?? '');
  if (str.includes(',') || str.includes('"') || str.includes('\n')) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

function downloadBlob(content, filename) {
  const blob = new Blob([content], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.setAttribute('download', filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export function IntakePage() {
  const { token } = useAuth();
  const { t } = useT();
  const fileInputRef = useRef(null);

  const [selectedFile, setSelectedFile] = useState(null);
  const [autoRoute, setAutoRoute] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [fileError, setFileError] = useState('');
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [result, setResult] = useState(null);

  const validateAndSelect = (file) => {
    setFileError('');
    setUploadError('');
    setResult(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const lowerName = (file.name || '').toLowerCase();
    if (!lowerName.endsWith('.csv')) {
      setSelectedFile(null);
      setFileError(t('intake.onlyCsvError'));
      return;
    }
    if (file.size === 0) {
      setSelectedFile(null);
      setFileError(t('intake.emptyCsvError'));
      return;
    }
    if (file.size > MAX_CSV_BYTES) {
      setSelectedFile(null);
      setFileError(t('intake.tooLargeError'));
      return;
    }
    setSelectedFile(file);
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setDragActive(false);
    const file = event.dataTransfer?.files?.[0];
    validateAndSelect(file);
  };

  const handleUpload = async (event) => {
    event.preventDefault();
    if (uploading) return;
    if (!selectedFile) {
      setFileError(t('intake.missingFileError'));
      return;
    }
    setUploading(true);
    setUploadError('');
    setFileError('');
    try {
      const summary = await managerApi.intakeCsv(token, selectedFile, autoRoute);
      setResult(summary);
    } catch (err) {
      setUploadError(translateApiError(err, t, 'intake.uploadError'));
    } finally {
      setUploading(false);
    }
  };

  const handleDownloadSkipped = () => {
    if (!result?.skipped?.length) return;
    const lines = [
      'row,account_masked,reason',
      ...result.skipped.map((row) =>
        [
          csvEscape(row.row),
          csvEscape(row.masked_account || (row.account_number ? maskAccount(row.account_number) : '')),
          csvEscape(row.reason),
        ].join(','),
      ),
    ];
    downloadBlob(lines.join('\n'), 'skipped-intake-rows.csv');
  };

  const handleDownloadSample = () => {
    downloadBlob(SAMPLE_CSV_TEMPLATE, 'recoveriq-sample-template.csv');
  };

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">{t('intake.title')}</h1>
          <p className="mgr-page-subtitle">
            {t('intake.subtitle')}
          </p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={handleDownloadSample}
          >
            <DownloadIcon size={16} />
            <span>{t('intake.sampleCsv')}</span>
          </button>
        </div>
      </header>

      <section className="mgr-panel mgr-panel--padded" aria-label={t('intake.formAria')}>
        <form className="form-stack" onSubmit={handleUpload} noValidate>
          <div
            className={`dropzone ${dragActive ? 'dropzone--active' : ''}`}
            onDragOver={(event) => {
              event.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={handleDrop}
          >
            <span className="dropzone__icon"><UploadIcon size={24} /></span>
            <p className="dropzone__title">
              {selectedFile ? selectedFile.name : t('intake.dropTitle')}
            </p>
            <p className="dropzone__meta">
              {selectedFile
                ? t('intake.selectedMeta', { kb: (selectedFile.size / 1024).toFixed(1) })
                : t('intake.acceptsMeta')}
            </p>
            <input
              ref={fileInputRef}
              id="intake-csv-input"
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              onChange={(event) => validateAndSelect(event.target.files?.[0])}
              disabled={uploading}
            />
            <button
              type="button"
              className="btn btn--secondary"
              disabled={uploading}
              onClick={() => fileInputRef.current?.click()}
            >
              {t('intake.chooseCsv')}
            </button>
          </div>

          {fileError && (
            <div className="notice notice--error" role="alert">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>{fileError}</span>
            </div>
          )}

          <label className="toggle-row" htmlFor="intake-auto-route">
            <input
              id="intake-auto-route"
              type="checkbox"
              checked={autoRoute}
              onChange={(event) => setAutoRoute(event.target.checked)}
              disabled={uploading}
            />
            <span>{t('intake.autoRouteLabel')}</span>
          </label>

          {uploadError && (
            <div className="notice notice--error" role="alert">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>{uploadError}</span>
            </div>
          )}

          {uploading && (
            <div className="notice notice--warning" role="status">
              <span className="spinner" aria-hidden="true" />
              <span>{t('intake.uploadingNotice')}</span>
            </div>
          )}

          <div>
            <button
              type="submit"
              className="btn"
              disabled={uploading}
              aria-busy={uploading}
            >
              {uploading ? <span className="spinner" aria-hidden="true" /> : <UploadIcon size={16} />}
              <span>{uploading ? t('intake.uploadingBtn') : t('intake.uploadBtn')}</span>
            </button>
          </div>
        </form>
      </section>

      {result && (
        <section className="form-stack" aria-label={t('intake.resultAria')}>
          <div className="notice notice--success" role="status">
            <span className="notice__icon"><CheckCircleIcon size={16} /></span>
            <span>
              {t('intake.successNotice')}
            </span>
          </div>

          <div className="mgr-stat-strip">
            <div className="mgr-stat">
              <span className="mgr-stat__value">{result.created}</span>
              <span className="mgr-stat__label">{t('intake.created')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{result.updated}</span>
              <span className="mgr-stat__label">{t('intake.updated')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{result.duplicates_blocked}</span>
              <span className="mgr-stat__label">{t('intake.duplicatesBlocked')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{result.skipped?.length || 0}</span>
              <span className="mgr-stat__label">{t('intake.skippedRows')}</span>
            </div>
          </div>

          {result.allocation && (
            <div className="notice" role="status">
              <span>
                {t('intake.autoAllocDone', {
                  field: result.allocation.routed_field,
                  digital: result.allocation.routed_digital,
                  allocated: result.allocation.allocated,
                  unassigned: result.allocation.unassigned?.length || 0,
                })}
              </span>
            </div>
          )}

          {result.skipped?.length > 0 && (
            <div className="mgr-panel">
              <div className="mgr-panel__head">
                <h2 className="mgr-panel__title">{t('intake.skippedRows')}</h2>
                <button
                  type="button"
                  className="btn btn--secondary"
                  onClick={handleDownloadSkipped}
                >
                  <DownloadIcon size={16} />
                  <span>{t('intake.downloadSkipped')}</span>
                </button>
              </div>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col" className="data-table__num">{t('intake.colRow')}</th>
                      <th scope="col">{t('intake.colAccountMasked')}</th>
                      <th scope="col">{t('intake.colReason')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.skipped.map((row, idx) => (
                      <tr key={`${row.row}-${idx}`}>
                        <td className="data-table__num">{row.row}</td>
                        <td className="num">{row.masked_account || (row.account_number ? maskAccount(row.account_number) : t('common.none'))}</td>
                        <td>{row.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      )}

      <section className="mgr-panel" aria-labelledby="sample-columns-heading">
        <div className="mgr-panel__head">
          <h2 id="sample-columns-heading" className="mgr-panel__title">{t('intake.sampleFormatHeading')}</h2>
          <span className="mgr-panel__meta">{t('intake.sampleFormatMeta')}</span>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">{t('intake.colName')}</th>
                <th scope="col">{t('intake.colDesc')}</th>
              </tr>
            </thead>
            <tbody>
              {CSV_COLUMNS.map((col) => (
                <tr key={col.name}>
                  <td className="data-table__primary num">{col.name}</td>
                  <td>{col.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
