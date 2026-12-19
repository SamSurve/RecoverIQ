import { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { AlertIcon } from '../components/Icons';
import { useAuth } from '../context/AuthContext';
import { getHomePathForRole } from '../utils/format';

const DEMO_USERS = ['agent1', 'agent2', 'l2manager', 'l1manager', 'exec'];

const DEMO_ENABLED =
  import.meta.env.DEV &&
  import.meta.env.VITE_ENABLE_DEMO_LOGIN === 'true' &&
  Boolean(import.meta.env.VITE_DEMO_PASSWORD);

export function LoginPage() {
  const { isAuthenticated, user, login, authNotice, clearAuthNotice } = useAuth();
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
        setErrorMessage(
          err.message || 'Account is temporarily locked after repeated failed sign-in attempts.',
        );
      } else if (err.status === 401) {
        setErrorMessage(err.message || 'Invalid username or password.');
      } else {
        setErrorMessage(err.message || 'Could not sign in right now. Please try again.');
      }
    } finally {
      setSubmitting(false);
      setBusyDemoUser('');
    }
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    if (!username.trim() || !password) {
      setErrorMessage('Enter both your username and password to continue.');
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
      <header className="login-header">
        <div className="brand-mark">
          <span className="brand-tile" aria-hidden="true">R</span>
          <span>RecoverIQ</span>
        </div>
        <h1 className="login-title">Sign in to field ops</h1>
        <p className="login-subtitle">One case. One trail. Full visibility.</p>
      </header>

      <section className="login-panel" aria-label="Account sign in">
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
            <label className="field__label" htmlFor="login-username">Username</label>
            <input
              id="login-username"
              name="username"
              type="text"
              autoComplete="username"
              className="field__control"
              placeholder="agent1"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={submitting}
              aria-required="true"
              aria-invalid={Boolean(errorMessage) && !isLocked}
            />
          </div>

          <div className="field">
            <label className="field__label" htmlFor="login-password">Password</label>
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
              Five failed attempts lock the account for 15 minutes.
            </span>
          </div>

          <button
            type="submit"
            className="btn btn--full"
            disabled={submitting}
            aria-busy={submitting && !busyDemoUser}
          >
            {submitting && !busyDemoUser && <span className="spinner" aria-hidden="true" />}
            <span>{submitting && !busyDemoUser ? 'Signing in…' : 'Sign in'}</span>
          </button>
        </form>

        {DEMO_ENABLED && (
          <div className="demo-section">
            <p className="demo-title">Demo login (development only)</p>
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
