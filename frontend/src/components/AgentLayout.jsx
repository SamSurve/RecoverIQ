import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { ListIcon, RefreshIcon, TrendingUpIcon, UserIcon } from './Icons';
import { IdleWarningModal } from './IdleWarningModal';
import { LogoutConfirmModal } from './LogoutConfirmModal';
import { SyncStatusChip } from './SyncStatusChip';

export function AgentLayout({ children }) {
  const { logout } = useAuth();
  const { hasUnsyncedItems, pendingCount, rejectedCount } = useOffline();
  const navigate = useNavigate();
  const [confirmLogoutOpen, setConfirmLogoutOpen] = useState(false);

  const performLogout = async () => {
    setConfirmLogoutOpen(false);
    await logout('');
    navigate('/login', { replace: true });
  };

  const handleLogoutClick = () => {
    if (hasUnsyncedItems) {
      setConfirmLogoutOpen(true);
      return;
    }
    performLogout();
  };

  return (
    <div className="app-shell">
      <header className="top-bar">
        <Link to="/agent" className="brand-mark" aria-label="RecoverIQ home">
          <span className="brand-tile" aria-hidden="true">R</span>
          <span className="brand-mark__text">RecoverIQ</span>
        </Link>
        <div className="top-bar__actions">
          <SyncStatusChip />
          <button type="button" className="btn btn--quiet" onClick={handleLogoutClick}>
            Log out
          </button>
        </div>
      </header>

      <main className="page-main">{children}</main>

      <nav className="bottom-nav bottom-nav--four" aria-label="Primary navigation">
        <NavLink to="/agent" end className="bottom-nav__link">
          <ListIcon />
          <span>Worklist</span>
        </NavLink>
        <NavLink to="/agent/sync" className="bottom-nav__link">
          <RefreshIcon size={20} />
          <span>{pendingCount > 0 ? `Sync (${pendingCount})` : 'Sync'}</span>
        </NavLink>
        <NavLink to="/agent/progress" className="bottom-nav__link">
          <TrendingUpIcon />
          <span>Progress</span>
        </NavLink>
        <NavLink to="/agent/profile" className="bottom-nav__link">
          <UserIcon />
          <span>Profile</span>
        </NavLink>
      </nav>

      <LogoutConfirmModal
        open={confirmLogoutOpen}
        pendingCount={pendingCount}
        rejectedCount={rejectedCount}
        onCancel={() => setConfirmLogoutOpen(false)}
        onConfirm={performLogout}
      />
      <IdleWarningModal />
    </div>
  );
}
