import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { formatRole } from '../utils/format';

export function ComingSoonPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout('');
    navigate('/login', { replace: true });
  };

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="brand-mark">
          <span className="brand-tile" aria-hidden="true">R</span>
          <span>RecoverIQ</span>
        </div>
        <div className="top-bar__actions">
          <button type="button" className="btn btn--quiet" onClick={handleLogout}>
            Log out
          </button>
        </div>
      </header>

      <main className="page-main page-main--plain">
        <section className="placeholder-panel">
          <h1 className="home-title">Dashboard coming in Module 8</h1>
          <p className="home-subtitle">
            Signed in as {user?.full_name} ({formatRole(user?.role)}).
          </p>
          <p className="timeline-item__detail">
            This release covers the mobile field-agent workspace. Manager and executive laptop dashboards arrive in Module 8.
          </p>
          <button type="button" className="btn btn--secondary" onClick={handleLogout}>
            Log out
          </button>
        </section>
      </main>
    </div>
  );
}
