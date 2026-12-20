import { useEffect, useRef, useState } from 'react';
import { agentApi } from '../api/client';
import { useT } from '../i18n';
import { translateApiError } from '../i18n/errorMap';
import { generateClientActionId } from '../offline/privacy';
import {
  formatDate,
  formatDateTime,
  formatLanguage,
  formatNoteReason,
  getSpeechLangCode,
  NOTE_LANGUAGE_OPTIONS,
  NOTE_REASON_OPTIONS,
} from '../utils/format';
import {
  AlertIcon,
  CalendarIcon,
  CheckCircleIcon,
  ClockIcon,
  KeyboardIcon,
  MicIcon,
  StopCircleIcon,
} from './Icons';
import { SentimentChip } from './StatusChip';

function getSpeechRecognitionCtor() {
  if (typeof window === 'undefined') return null;
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

export function BorrowerNoteSection({
  token,
  caseId,
  caseLabel,
  defaultLanguage = 'en',
  isOnline = true,
  onQueueOffline,
  onSaved,
  onPrefillPromise,
}) {
  const { t, lang } = useT();
  const normalizedDefault = NOTE_LANGUAGE_OPTIONS.some((o) => o.value === defaultLanguage)
    ? defaultLanguage
    : 'en';

  const [text, setText] = useState('');
  const [language, setLanguage] = useState(normalizedDefault);
  const [source, setSource] = useState('TYPED');
  const [reasonCode, setReasonCode] = useState('');
  const [statedPromiseDate, setStatedPromiseDate] = useState('');

  const [listening, setListening] = useState(false);
  const [interimText, setInterimText] = useState('');
  const [voiceMessage, setVoiceMessage] = useState('');

  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [savedNote, setSavedNote] = useState(null);

  const recognitionRef = useRef(null);
  const submitLockRef = useRef(false);
  const baseTextRef = useRef('');

  useEffect(() => {
    setLanguage(normalizedDefault);
  }, [normalizedDefault]);

  useEffect(() => {
    return () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // Ignore teardown errors on browsers with partial SpeechRecognition support.
        }
        recognitionRef.current = null;
      }
    };
  }, []);

  const stopListening = () => {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // Ignore stop errors if already ended.
      }
    }
    setListening(false);
    setInterimText('');
  };

  const startListening = () => {
    setVoiceMessage('');
    setFormError('');

    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceMessage(t('notes.voiceUnavailable'));
      return;
    }

    try {
      const recognition = new Ctor();
      recognition.lang = getSpeechLangCode(language);
      recognition.interimResults = true;
      recognition.continuous = true;
      recognitionRef.current = recognition;
      baseTextRef.current = text.trim();

      recognition.onstart = () => {
        setListening(true);
        setInterimText('');
      };

      recognition.onresult = (event) => {
        let finalChunk = '';
        let interimChunk = '';
        for (let i = 0; i < event.results.length; i += 1) {
          const result = event.results[i];
          const piece = result[0]?.transcript || '';
          if (result.isFinal) {
            finalChunk += `${piece} `;
          } else {
            interimChunk += piece;
          }
        }
        const cleanedFinal = finalChunk.trim();
        if (cleanedFinal) {
          const combined = baseTextRef.current
            ? `${baseTextRef.current} ${cleanedFinal}`
            : cleanedFinal;
          setText(combined);
          setSource('VOICE');
        }
        setInterimText(interimChunk.trim());
      };

      recognition.onerror = (event) => {
        const errCode = event?.error || '';
        if (errCode === 'not-allowed' || errCode === 'service-not-allowed') {
          setVoiceMessage(`${t('notes.voiceUnavailable')} ${t('notes.micDenied')}`);
        } else if (errCode === 'network') {
          setVoiceMessage(t('notes.speechNetwork'));
        } else if (errCode === 'audio-capture') {
          setVoiceMessage(`${t('notes.voiceUnavailable')} ${t('notes.noMic')}`);
        } else if (errCode !== 'aborted' && errCode !== 'no-speech') {
          setVoiceMessage(t('notes.voiceUnavailable'));
        }
        setListening(false);
        setInterimText('');
      };

      recognition.onend = () => {
        setListening(false);
        setInterimText('');
        recognitionRef.current = null;
      };

      recognition.start();
    } catch {
      setVoiceMessage(t('notes.voiceUnavailable'));
      setListening(false);
      setInterimText('');
    }
  };

  const handleTextChange = (event) => {
    const nextValue = event.target.value;
    setText(nextValue);
    setFormError('');
    if (!nextValue.trim()) {
      setSource('TYPED');
    }
  };

  const handleSave = async (event) => {
    event.preventDefault();
    if (submitLockRef.current || saving) return;

    if (listening) {
      stopListening();
    }

    if (!text.trim()) {
      setFormError(t('notes.emptyError'));
      return;
    }

    submitLockRef.current = true;
    setSaving(true);
    setFormError('');
    const clientActionId = generateClientActionId();
    const capturedAt = new Date().toISOString();
    const notePayload = {
      text,
      language,
      source,
      reason_code: reasonCode || null,
      stated_promise_date: statedPromiseDate || null,
    };

    const saveOffline = async (prefixMsg) => {
      if (typeof onQueueOffline !== 'function') {
        throw new Error(t('notes.needsConnection'));
      }
      await onQueueOffline({
        type: 'NOTE',
        caseId,
        caseLabel,
        payload: notePayload,
        capturedAt,
        clientActionId,
      });
      setSavedNote({
        ...notePayload,
        id: `pending-${clientActionId}`,
        created_at: capturedAt,
        waiting_to_sync: true,
        notice_prefix: prefixMsg,
      });
      setText('');
      setSource('TYPED');
      setReasonCode('');
      setStatedPromiseDate('');
      setInterimText('');
      setVoiceMessage('');
    };

    try {
      if (!isOnline) {
        await saveOffline(t('notes.saveOfflineMsg'));
        return;
      }
      const created = await agentApi.createNote(token, caseId, {
        ...notePayload,
        client_action_id: clientActionId,
        captured_at: capturedAt,
      });
      setSavedNote(created);
      setText('');
      setSource('TYPED');
      setReasonCode('');
      setStatedPromiseDate('');
      setInterimText('');
      setVoiceMessage('');
      if (typeof onSaved === 'function') {
        await onSaved(created);
      }
    } catch (err) {
      if (err?.status === 0 && typeof onQueueOffline === 'function') {
        try {
          await saveOffline(t('notes.saveDroppedMsg'));
          return;
        } catch {
          setFormError(t('notes.queueError'));
          return;
        }
      }
      setFormError(translateApiError(err, t, 'notes.saveError'));
    } finally {
      submitLockRef.current = false;
      setSaving(false);
    }
  };

  return (
    <section className="action-panel" aria-labelledby="note-heading">
      <h2 id="note-heading" className="section-heading">{t('notes.heading')}</h2>

      <form className="form-stack" onSubmit={handleSave} noValidate>
        <div className="field">
          <label className="field__label" htmlFor="note-language">{t('notes.language')}</label>
          <select
            id="note-language"
            className="field__control"
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            disabled={saving || listening}
          >
            {NOTE_LANGUAGE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {formatLanguage(opt.value)} ({opt.nativeLabel})
              </option>
            ))}
          </select>
        </div>

        <div className="note-voice-row">
          {!listening ? (
            <button
              type="button"
              className="btn btn--secondary"
              onClick={startListening}
              disabled={saving || !isOnline}
            >
              <MicIcon size={16} />
              <span>{t('notes.voice')}</span>
            </button>
          ) : (
            <button
              type="button"
              className="btn btn--danger"
              onClick={stopListening}
            >
              <StopCircleIcon size={16} />
              <span>{t('notes.stop')}</span>
            </button>
          )}

          <span className="note-source-chip">
            {source === 'VOICE' ? <MicIcon size={13} /> : <KeyboardIcon size={13} />}
            <span>{source === 'VOICE' ? t('notes.voiceTranscript') : t('notes.typed')}</span>
          </span>

          {!isOnline && (
            <span className="field__helper">
              {t('notes.voiceOfflineHint')}
            </span>
          )}
          {listening && (
            <span className="note-voice-status" role="status" aria-live="polite">
              {t('notes.listening', { lang: getSpeechLangCode(language) })}
            </span>
          )}
        </div>

        {voiceMessage && (
          <div className="notice notice--warning" role="status">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>{voiceMessage}</span>
          </div>
        )}

        {listening && interimText && (
          <p className="note-interim" aria-live="polite">
            {interimText}
          </p>
        )}

        <div className="field">
          <label className="field__label" htmlFor="note-text">
            {t('notes.wordsLabel')}
          </label>
          <textarea
            id="note-text"
            className="field__control note-textarea"
            lang={language}
            placeholder={t('notes.wordsPlaceholder')}
            value={text}
            onChange={handleTextChange}
            disabled={saving}
            maxLength={2000}
            aria-required="true"
            aria-invalid={Boolean(formError)}
            aria-describedby="note-help"
          />
          <p id="note-help" className="note-help">
            {t('notes.helpText')}
          </p>
        </div>

        <div className="field">
          <label className="field__label" htmlFor="note-reason">{t('notes.reasonLabel')}</label>
          <select
            id="note-reason"
            className="field__control"
            value={reasonCode}
            onChange={(e) => setReasonCode(e.target.value)}
            disabled={saving}
          >
            <option value="">{t('notes.notSpecified')}</option>
            {NOTE_REASON_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>{formatNoteReason(opt.value)}</option>
            ))}
          </select>
        </div>

        <div className="field">
          <label className="field__label" htmlFor="note-promise-date">
            {t('notes.statedDateLabel')}
          </label>
          <input
            id="note-promise-date"
            type="date"
            className="field__control num"
            value={statedPromiseDate}
            onChange={(e) => setStatedPromiseDate(e.target.value)}
            disabled={saving}
          />
          <span className="field__helper">
            {t('notes.statedDateHelp')}
          </span>
        </div>

        {formError && (
          <div className="notice notice--error" role="alert">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>{formError}</span>
          </div>
        )}

        <button
          type="submit"
          className="btn btn--full"
          disabled={saving}
          aria-busy={saving}
        >
          {saving && <span className="spinner" aria-hidden="true" />}
          <span>{saving ? t('notes.savingNote') : t('notes.saveNote')}</span>
        </button>
      </form>

      {savedNote && (
        <div
          className={`notice ${savedNote.waiting_to_sync ? 'notice--warning' : 'notice--success'}`}
          role="status"
        >
          <span className="notice__icon">
            {savedNote.waiting_to_sync ? <ClockIcon size={16} /> : <CheckCircleIcon size={16} />}
          </span>
          <div className="form-stack">
            <div className="note-item__tags">
              <strong>{savedNote.waiting_to_sync ? t('sync.waitingToSync') : t('notes.noteSaved')}</strong>
              {savedNote.sentiment && <SentimentChip sentiment={savedNote.sentiment} />}
              <span className="note-source-chip">
                {savedNote.source === 'VOICE' ? <MicIcon size={12} /> : <KeyboardIcon size={12} />}
                <span>{savedNote.source}</span>
              </span>
            </div>
            {savedNote.notice_prefix && <span>{savedNote.notice_prefix}</span>}
            <p className="note-text" lang={savedNote.language}>{savedNote.text}</p>
            <span className="timeline-item__time num">
              {formatLanguage(savedNote.language)}
              {savedNote.reason_code ? `, ${formatNoteReason(savedNote.reason_code)}` : ''}
              {savedNote.created_at ? ` · ${formatDateTime(savedNote.created_at, lang)}` : ''}
            </span>
            {savedNote.stated_promise_date && typeof onPrefillPromise === 'function' && (
              <button
                type="button"
                className="btn btn--secondary btn--nowrap"
                onClick={() => onPrefillPromise(savedNote.stated_promise_date, savedNote.text)}
              >
                <CalendarIcon size={14} />
                <span>{t('notes.createPromiseWithDate', { date: formatDate(savedNote.stated_promise_date, lang) })}</span>
              </button>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

export function BorrowerNotesList({ notes = [], onPrefillPromise, canCreatePromise = false }) {
  const { t, lang } = useT();
  if (!notes.length) {
    return <p className="home-subtitle">{t('notes.emptyList')}</p>;
  }

  return (
    <ul className="note-list">
      {notes.map((note) => (
        <li key={note.id} className="note-item">
          <div className="note-item__head">
            <div className="note-item__tags">
              <SentimentChip sentiment={note.sentiment} />
              <span className="note-source-chip">
                {note.source === 'VOICE' ? <MicIcon size={12} /> : <KeyboardIcon size={12} />}
                <span>{note.source === 'VOICE' ? t('notes.voiceLabel') : t('notes.typed')}</span>
              </span>
              <span className="note-source-chip">{formatLanguage(note.language)}</span>
            </div>
            <span className="timeline-item__time num">{formatDateTime(note.created_at, lang)}</span>
          </div>

          <p className="note-text" lang={note.language}>{note.text}</p>

          <div className="note-meta">
            <span>{t('notes.byAgent', { name: note.agent_name })}</span>
            {note.reason_code && <span>{t('notes.reasonMeta', { reason: formatNoteReason(note.reason_code) })}</span>}
            {note.stated_promise_date && (
              <span className="num">{t('notes.statedDateMeta', { date: formatDate(note.stated_promise_date, lang) })}</span>
            )}
            {note.sentiment_original && note.sentiment_original !== note.sentiment && (
              <span>{t('notes.originalRule', { label: note.sentiment_original })}</span>
            )}
            {note.recorded_offline && (
              <span className="status-chip">
                <ClockIcon size={12} />
                <span>{t('sync.recordedOffline')}</span>
              </span>
            )}
            {note.waiting_to_sync && (
              <span className="status-chip status-chip--warning">
                <ClockIcon size={12} />
                <span>{t('sync.waitingToSync')}</span>
              </span>
            )}
          </div>

          {canCreatePromise && note.stated_promise_date && typeof onPrefillPromise === 'function' && (
            <div>
              <button
                type="button"
                className="btn btn--quiet btn--nowrap"
                onClick={() => onPrefillPromise(note.stated_promise_date, note.text)}
              >
                <CalendarIcon size={14} />
                <span>{t('notes.createPromise')}</span>
              </button>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}
