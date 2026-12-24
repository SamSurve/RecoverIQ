import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { AlertIcon, CheckCircleIcon, LockIcon, RefreshIcon } from '../../components/Icons';
import { ModalDialog } from '../../components/ModalDialog';
import { useAuth } from '../../context/AuthContext';
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import { pluralize } from '../../utils/format';

const HH_MM_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

const SETTING_GROUPS = [
  {
    id: 'routing',
    title: 'Routing',
    description: 'Controls channel split between field agents and digital nudges, plus agent case caps.',
    fields: [
      {
        key: 'field_score_threshold',
        label: 'Field score threshold',
        type: 'int',
        min: 0,
        max: 100,
        rangeLabel: 'Whole number, 0 to 100',
        help: 'Cases at or above this score route to Field; lower scores route to Digital.',
      },
      {
        key: 'max_cases_per_agent',
        label: 'Max cases per agent',
        type: 'int',
        min: 1,
        max: 200,
        rangeLabel: 'Whole number, 1 to 200',
        help: 'Maximum open cases a field agent may hold before allocation marks overflow unassigned.',
      },
    ],
  },
  {
    id: 'contact',
    title: 'Contact rules',
    description: 'Fair-practice quiet hours and weekly frequency cap enforced by the nudge engine.',
    fields: [
      {
        key: 'quiet_hours_start',
        label: 'Quiet hours start (24h)',
        type: 'time',
        rangeLabel: 'Format HH:MM (00:00 to 23:59)',
        help: 'Digital nudges stop at this local time (Asia/Kolkata).',
      },
      {
        key: 'quiet_hours_end',
        label: 'Quiet hours end (24h)',
        type: 'time',
        rangeLabel: 'Format HH:MM (00:00 to 23:59)',
        help: 'Digital nudges resume at this local time (Asia/Kolkata).',
      },
      {
        key: 'max_contacts_per_week',
        label: 'Max contacts per week',
        type: 'int',
        min: 1,
        max: 21,
        rangeLabel: 'Whole number, 1 to 21',
        help: 'Maximum SENT outbound contacts allowed per case in any trailing 7-day window.',
      },
    ],
  },
  {
    id: 'promises',
    title: 'Promises',
    description: 'Bounds for agent-recorded repayment promises and broken-promise grace windows.',
    fields: [
      {
        key: 'promise_max_days',
        label: 'Promise max days',
        type: 'int',
        min: 1,
        max: 60,
        rangeLabel: 'Whole number, 1 to 60',
        help: 'Farthest allowed promised date from today when recording a promise-to-pay.',
      },
      {
        key: 'promise_grace_hours',
        label: 'Promise grace hours',
        type: 'int',
        min: 0,
        max: 168,
        rangeLabel: 'Whole number, 0 to 168',
        help: 'Wait hours after end of promised date before an uncovered promise turns Broken.',
      },
    ],
  },
  {
    id: 'links',
    title: 'Payment links',
    description: 'Expiry duration for one-time borrower payment links sent inside digital nudges.',
    fields: [
      {
        key: 'payment_link_ttl_hours',
        label: 'Payment link TTL (hours)',
        type: 'int',
        min: 1,
        max: 720,
        rangeLabel: 'Whole number, 1 to 720',
        help: 'Hours a newly generated /pay/:token link stays valid before expiring.',
      },
    ],
  },
  {
    id: 'defaults',
    title: 'Default classification',
    description: 'Threshold used to flag accounts as default during intake and reclassification.',
    hasReclassify: true,
    fields: [
      {
        key: 'default_missed_emis',
        label: 'Default missed EMIs',
        type: 'int',
        min: 1,
        max: 12,
        rangeLabel: 'Whole number, 1 to 12',
        help: 'Cases with missed EMIs greater than or equal to this count are flagged as default.',
      },
    ],
  },
  {
    id: 'learning',
    title: 'Learning and retention',
    description: 'Minimum sample threshold for rule-weight tuning suggestions and cleanup window for expired overrides and rejected suggestions.',
    fields: [
      {
        key: 'learning_min_cases',
        label: 'Minimum decided cases',
        type: 'int',
        min: 5,
        max: 500,
        rangeLabel: 'Whole number, 5 to 500',
        help: 'Learning suggestions stay paused until at least this many cases have confirmed outcomes.',
      },
      {
        key: 'learning_retention_days',
        label: 'Learning retention days',
        type: 'int',
        min: 30,
        max: 3650,
        rangeLabel: 'Whole number, 30 to 3650',
        help: 'Expired/revoked score overrides and rejected suggestions older than this are pruned automatically.',
      },
    ],
  },
  {
    id: 'costs',
    title: 'Cost assumptions (illustrative)',
    description: 'ILLUSTRATIVE ASSUMPTIONS in INR used to compute cost per recovery on the Overview dashboard.',
    fields: [
      {
        key: 'cost_per_visit',
        label: 'Cost per visit (INR)',
        type: 'decimal',
        min: 0,
        max: 100000,
        rangeLabel: 'Number, 0 to 100000',
        help: 'Assumed cost per field visit check-in (illustrative default: 250).',
      },
      {
        key: 'cost_per_nudge',
        label: 'Cost per nudge (INR)',
        type: 'decimal',
        min: 0,
        max: 100000,
        rangeLabel: 'Number, 0 to 100000',
        help: 'Assumed cost per SENT WhatsApp/SMS/Email nudge (illustrative default: 2).',
      },
      {
        key: 'cost_per_call',
        label: 'Cost per call (INR)',
        type: 'decimal',
        min: 0,
        max: 100000,
        rangeLabel: 'Number, 0 to 100000',
        help: 'Assumed cost per logged outbound call (illustrative default: 15).',
      },
    ],
  },
  {
    id: 'route',
    title: 'Route suggestions',
    description: 'Weights and stop cap for suggested visit order using straight-line distances between approximate pin-code centres (not road routing).',
    fields: [
      {
        key: 'route_max_stops',
        label: 'Max route stops',
        type: 'int',
        min: 1,
        max: 100,
        rangeLabel: 'Whole number, 1 to 100',
        help: 'Hard cap on mapped stops included in one suggested route plan (default: 25).',
      },
      {
        key: 'route_risk_weight',
        label: 'Route risk weight',
        type: 'decimal',
        min: 0,
        max: 10,
        rangeLabel: 'Number, 0 to 10',
        help: 'Higher values pull higher-risk cases earlier in the suggested stop order.',
      },
      {
        key: 'route_distance_weight',
        label: 'Route distance weight',
        type: 'decimal',
        min: 0,
        max: 10,
        rangeLabel: 'Number, 0 to 10',
        help: 'Higher values favour shorter straight-line pin-code hops.',
      },
    ],
  },
];

function validateField(field, rawValue) {
  const str = String(rawValue ?? '').trim();
  if (!str) {
    return `${field.label} is required.`;
  }
  if (field.type === 'time') {
    if (!HH_MM_RE.test(str)) {
      return `${field.label} must use 24-hour HH:MM format (for example 20:00).`;
    }
    return '';
  }
  if (field.type === 'decimal') {
    const num = Number(str);
    if (!Number.isFinite(num) || num < field.min || num > field.max) {
      return `${field.label} must be between ${field.min} and ${field.max}.`;
    }
    return '';
  }
  if (!/^-?\d+$/.test(str)) {
    return `${field.label} must be a whole number between ${field.min} and ${field.max}.`;
  }
  const num = Number(str);
  if (!Number.isInteger(num) || num < field.min || num > field.max) {
    return `${field.label} must be between ${field.min} and ${field.max}.`;
  }
  return '';
}

function toDraftMap(data) {
  const map = {};
  SETTING_GROUPS.forEach((group) => {
    group.fields.forEach((field) => {
      map[field.key] = data?.[field.key] !== undefined && data?.[field.key] !== null
        ? String(data[field.key])
        : '';
    });
  });
  return map;
}

export function SettingsPage() {
  const { token, user } = useAuth();
  const { t } = useT();
  const isReadOnly = user?.role === 'L2_MANAGER';

  const [savedValues, setSavedValues] = useState(null);
  const [draft, setDraft] = useState({});
  const [fieldErrors, setFieldErrors] = useState({});
  const [groupFeedback, setGroupFeedback] = useState({});
  const [savingGroup, setSavingGroup] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [confirmReclassify, setConfirmReclassify] = useState(false);
  const [reclassifying, setReclassifying] = useState(false);
  const [reclassifyResult, setReclassifyResult] = useState(null);

  const loadSettings = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const data = await managerApi.getSettings(token);
      setSavedValues(data);
      setDraft(toDraftMap(data));
      setFieldErrors({});
    } catch (err) {
      setError(translateApiError(err, t, 'settings.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, t]);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  const handleChange = (field, value) => {
    setDraft((prev) => ({ ...prev, [field.key]: value }));
    const err = validateField(field, value);
    setFieldErrors((prev) => ({ ...prev, [field.key]: err }));
    setGroupFeedback({});
  };

  const handleSaveGroup = async (event, group) => {
    event.preventDefault();
    if (isReadOnly || savingGroup) return;

    const nextErrors = {};
    let hasError = false;
    const payload = {};

    group.fields.forEach((field) => {
      const err = validateField(field, draft[field.key]);
      if (err) {
        nextErrors[field.key] = err;
        hasError = true;
      } else {
        const clean = String(draft[field.key]).trim();
        payload[field.key] =
          field.type === 'int' || field.type === 'decimal' ? Number(clean) : clean;
      }
    });

    if (hasError) {
      setFieldErrors((prev) => ({ ...prev, ...nextErrors }));
      setGroupFeedback((prev) => ({
        ...prev,
        [group.id]: {
          type: 'error',
          text: 'Fix the highlighted values before saving this group.',
        },
      }));
      return;
    }

    setSavingGroup(group.id);
    setGroupFeedback((prev) => ({ ...prev, [group.id]: null }));
    try {
      const updated = await managerApi.updateSettings(token, payload);
      setSavedValues(updated);
      setDraft(toDraftMap(updated));
      const hint =
        group.id === 'defaults'
          ? ' Settings saved. Click Reclassify defaults to update existing cases.'
          : ' Settings saved and written to the audit log.';
      setGroupFeedback((prev) => ({
        ...prev,
        [group.id]: {
          type: 'success',
          text: `${group.title} updated.${hint}`,
        },
      }));
    } catch (err) {
      setGroupFeedback((prev) => ({
        ...prev,
        [group.id]: {
          type: 'error',
          text: err.message || 'Could not save these settings.',
        },
      }));
    } finally {
      setSavingGroup('');
    }
  };

  const handleReclassify = async () => {
    if (isReadOnly || reclassifying) return;
    setReclassifying(true);
    setReclassifyResult(null);
    try {
      const res = await managerApi.reclassifyDefaults(token);
      setReclassifyResult({
        type: 'success',
        text: `Reclassified ${pluralize(res.evaluated, 'case')} at threshold ${res.threshold} missed EMIs: ${res.changed} changed (${res.marked_default} marked default, ${res.cleared_default} cleared).`,
      });
      setConfirmReclassify(false);
    } catch (err) {
      setReclassifyResult({
        type: 'error',
        text: err.message || 'Could not reclassify default flags.',
      });
      setConfirmReclassify(false);
    } finally {
      setReclassifying(false);
    }
  };

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">{t('settings.title')}</h1>
          <p className="mgr-page-subtitle">
            {t('settings.subtitle')}
          </p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadSettings}
            disabled={loading || Boolean(savingGroup)}
          >
            <RefreshIcon size={16} />
            <span>{t('settings.reload')}</span>
          </button>
        </div>
      </header>

      {isReadOnly && (
        <div className="notice notice--warning" role="note">
          <span className="notice__icon"><LockIcon size={16} /></span>
          <span>
            {t('settings.readOnlyNote')}
          </span>
        </div>
      )}

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('settings.loading')}>
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title={t('settings.loadErrorTitle')}
          message={error}
          onRetry={loadSettings}
        />
      )}

      {!loading && !error && savedValues && (
        <div className="settings-groups">
          {SETTING_GROUPS.map((group) => {
            const feedback = groupFeedback[group.id];
            const isSavingThis = savingGroup === group.id;
            return (
              <section
                key={group.id}
                className="mgr-panel mgr-panel--padded"
                aria-labelledby={`settings-${group.id}-heading`}
              >
                <div>
                  <h2 id={`settings-${group.id}-heading`} className="mgr-panel__title">
                    {group.title}
                  </h2>
                  <p className="mgr-page-subtitle">{group.description}</p>
                </div>

                <form
                  className="form-stack"
                  onSubmit={(event) => handleSaveGroup(event, group)}
                  noValidate
                >
                  <div className="settings-grid">
                    {group.fields.map((field) => {
                      const err = fieldErrors[field.key];
                      const currentVal = savedValues[field.key];
                      return (
                        <div key={field.key} className="field">
                          <label className="field__label" htmlFor={`setting-${field.key}`}>
                            {field.label}
                          </label>
                          <input
                            id={`setting-${field.key}`}
                            type={field.type === 'int' || field.type === 'decimal' ? 'number' : 'text'}
                            inputMode={field.type === 'decimal' ? 'decimal' : field.type === 'int' ? 'numeric' : 'text'}
                            step={field.type === 'decimal' ? '0.01' : undefined}
                            min={field.min}
                            max={field.max}
                            className="field__control num"
                            placeholder={field.type === 'time' ? '20:00' : String(currentVal)}
                            value={draft[field.key] ?? ''}
                            onChange={(e) => handleChange(field, e.target.value)}
                            onBlur={(e) =>
                              setFieldErrors((prev) => ({
                                ...prev,
                                [field.key]: validateField(field, e.target.value),
                              }))
                            }
                            disabled={isReadOnly || isSavingThis}
                            aria-invalid={Boolean(err)}
                            aria-describedby={`setting-help-${field.key}`}
                          />
                          <span className="settings-range num">
                            Current value: {currentVal} ({field.rangeLabel})
                          </span>
                          <span
                            id={`setting-help-${field.key}`}
                            className={`field__helper ${err ? 'field__helper--error' : ''}`}
                            role={err ? 'alert' : undefined}
                          >
                            {err || field.help}
                          </span>
                        </div>
                      );
                    })}
                  </div>

                  {feedback && (
                    <div
                      className={`notice ${feedback.type === 'success' ? 'notice--success' : 'notice--error'}`}
                      role={feedback.type === 'success' ? 'status' : 'alert'}
                    >
                      <span className="notice__icon">
                        {feedback.type === 'success' ? (
                          <CheckCircleIcon size={16} />
                        ) : (
                          <AlertIcon size={16} />
                        )}
                      </span>
                      <span>{feedback.text}</span>
                    </div>
                  )}

                  {group.hasReclassify && reclassifyResult && (
                    <div
                      className={`notice ${
                        reclassifyResult.type === 'success' ? 'notice--success' : 'notice--error'
                      }`}
                      role={reclassifyResult.type === 'success' ? 'status' : 'alert'}
                    >
                      <span className="notice__icon">
                        {reclassifyResult.type === 'success' ? (
                          <CheckCircleIcon size={16} />
                        ) : (
                          <AlertIcon size={16} />
                        )}
                      </span>
                      <span>{reclassifyResult.text}</span>
                    </div>
                  )}

                  <div className="settings-footer">
                    {group.hasReclassify ? (
                      <button
                        type="button"
                        className="btn btn--secondary"
                        disabled={isReadOnly || reclassifying || Boolean(savingGroup)}
                        aria-busy={reclassifying}
                        onClick={() => setConfirmReclassify(true)}
                      >
                        {reclassifying && <span className="spinner" aria-hidden="true" />}
                        <span>{reclassifying ? 'Reclassifying…' : 'Reclassify defaults'}</span>
                      </button>
                    ) : (
                      <span className="settings-range">{t('settings.auditedHint')}</span>
                    )}

                    <button
                      type="submit"
                      className="btn"
                      disabled={isReadOnly || isSavingThis}
                      aria-busy={isSavingThis}
                    >
                      {isSavingThis && <span className="spinner" aria-hidden="true" />}
                      <span>{isSavingThis ? 'Saving…' : `Save ${group.title}`}</span>
                    </button>
                  </div>
                </form>
              </section>
            );
          })}
        </div>
      )}

      <ModalDialog
        open={confirmReclassify}
        title="Confirm reclassify defaults"
        description={`Re-evaluates the default flag on every case using the active saved threshold (${savedValues?.default_missed_emis ?? 3} missed EMIs).`}
        onClose={() => setConfirmReclassify(false)}
        busy={reclassifying}
      >
        <div className="modal-actions">
          <button
            type="button"
            className="btn btn--secondary"
            disabled={reclassifying}
            onClick={() => setConfirmReclassify(false)}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn"
            disabled={reclassifying}
            aria-busy={reclassifying}
            onClick={handleReclassify}
          >
            {reclassifying && <span className="spinner" aria-hidden="true" />}
            <span>{reclassifying ? 'Reclassifying…' : 'Confirm reclassify'}</span>
          </button>
        </div>
      </ModalDialog>
    </>
  );
}
