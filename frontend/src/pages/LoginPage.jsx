import { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { AlertIcon } from '../components/Icons';
import { LanguageSwitcher } from '../components/LanguageSwitcher';
import { useAuth } from '../context/AuthContext';
import { useT } from '../i18n';
import { translateApiError } from '../i18n/errorMap';
import { getHomePathForRole } from '../utils/format';

const DEMO_USERS = ['agent1', 'agent2', 'l2manager', 'l1manager', 'exec'];

const DEMO_ENABLED =
  import.meta.env.DEV &&
  import.meta.env.VITE_ENABLE_DEMO_LOGIN === 'true' &&
  Boolean(import.meta.env.VITE_DEMO_PASSWORD);

export function LoginPage() {
  const { isAuthenticated, user, login, authNotice, clearAuthNotice } = useAuth();
  const { t } = useT();
  const navigate = useNavigate();

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [busyDemoUser, setBusyDemoUser] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [isLocked, setIsLocked] = useState(false);

  if (isAuthenticated && user) {
    return <Navigate to={getHomePathForRole(user.role)} replace />;
  }

  const performLogin = async (targetUsername, targetPassword, demoLabel = '') => {
    setErrorMessage('');
    setIsLocked(false);
    clearAuthNotice();
    setSubmitting(true);
    setBusyDemoUser(demoLabel);
    try {
      const signedIn = await login(targetUsername.trim(), targetPassword);
      navigate(getHomePathForRole(signedIn.role), { replace: true });
    } catch (err) {
      if (err.status === 423) {
        setIsLocked(true);
        setErrorMessage(translateApiError(err, t, 'auth.accountLocked'));
      } else if (err.status === 401) {
        setErrorMessage(translateApiError(err, t, 'auth.invalidCredentials'));
      } else {
        setErrorMessage(translateApiError(err, t, 'auth.signInError'));
      }
    } finally {
      setSubmitting(false);
      setBusyDemoUser('');
    }
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    if (!username.trim() || !password) {
      setErrorMessage(t('auth.missingCredentials'));
      return;
    }
    performLogin(username, password);
  };

  const handleDemoLogin = (demoUsername) => {
    setUsername(demoUsername);
    performLogin(demoUsername, import.meta.env.VITE_DEMO_PASSWORD, demoUsername);
  };

  return (
    <main className="login-shell">
      <div className="login-lang-row">
        <LanguageSwitcher id="login-lang-switcher" />
      </div>

      <header className="login-header">
        <div className="brand-mark">
          <span className="brand-tile" aria-hidden="true">R</span>
          <span>{t('common.appName')}</span>
        </div>
        <h1 className="login-title">{t('auth.signInTitle')}</h1>
        <p className="login-subtitle">{t('common.motto')}</p>
      </header>

      <section className="login-panel" aria-label={t('auth.accountSignInLabel')}>
        {authNotice && (
          <div className="notice notice--warning" role="status">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>{authNotice}</span>
          </div>
        )}

        {errorMessage && (
          <div
            className={`notice ${isLocked ? 'notice--warning' : 'notice--error'}`}
            role="alert"
          >
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>{errorMessage}</span>
          </div>
        )}

        <form className="form-stack" onSubmit={handleSubmit} noValidate>
          <div className="field">
            <label className="field__label" htmlFor="login-username">{t('auth.username')}</label>
            <input
              id="login-username"
              name="username"
              type="text"
              autoComplete="username"
              className="field__control"
              placeholder={t('auth.usernamePlaceholder')}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={submitting}
              aria-required="true"
              aria-invalid={Boolean(errorMessage) && !isLocked}
            />
          </div>

          <div className="field">
            <label className="field__label" htmlFor="login-password">{t('auth.password')}</label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete="current-password"
              className="field__control"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting}
              aria-required="true"
              aria-invalid={Boolean(errorMessage) && !isLocked}
            />
            <span className="field__helper">
              {t('auth.lockoutHelper')}
            </span>
          </div>

          <button
            type="submit"
            className="btn btn--full"
            disabled={submitting}
            aria-busy={submitting && !busyDemoUser}
          >
            {submitting && !busyDemoUser && <span className="spinner" aria-hidden="true" />}
            <span>{submitting && !busyDemoUser ? t('auth.signingIn') : t('auth.signIn')}</span>
          </button>
        </form>

        {DEMO_ENABLED && (
          <div className="demo-section">
            <p className="demo-title">{t('auth.demoLoginTitle')}</p>
            <div className="demo-grid">
              {DEMO_USERS.map((demoUser) => (
                <button
                  key={demoUser}
                  type="button"
                  className="btn btn--secondary"
                  disabled={submitting}
                  aria-busy={busyDemoUser === demoUser}
                  onClick={() => handleDemoLogin(demoUser)}
                >
                  {busyDemoUser === demoUser && <span className="spinner" aria-hidden="true" />}
                  <span>{demoUser}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </section>
    </main>
  );
}
