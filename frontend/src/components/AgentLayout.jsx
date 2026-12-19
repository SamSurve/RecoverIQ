import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { ListIcon, TrendingUpIcon, UserIcon } from './Icons';

export function AgentLayout({ children }) {
  const { logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout('');
    navigate('/login', { replace: true });
  };

  return (
    <div className="app-shell">
      <header className="top-bar">
        <Link to="/agent" className="brand-mark" aria-label="RecoverIQ home">
          <span className="brand-tile" aria-hidden="true">R</span>
          <span>RecoverIQ</span>
        </Link>
        <div className="top-bar__actions">
          <button type="button" className="btn btn--quiet" onClick={handleLogout}>
            Log out
          </button>
        </div>
      </header>

      <main className="page-main">{children}</main>

      <nav className="bottom-nav" aria-label="Primary navigation">
        <NavLink to="/agent" end className="bottom-nav__link">
          <ListIcon />
          <span>Worklist</span>
        </NavLink>
        <NavLink to="/agent/progress" className="bottom-nav__link">
          <TrendingUpIcon />
          <span>My progress</span>
        </NavLink>
        <NavLink to="/agent/profile" className="bottom-nav__link">
          <UserIcon />
          <span>Profile</span>
        </NavLink>
      </nav>
    </div>
  );
}
