import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { useT } from '../i18n';
import { ListIcon, RefreshIcon, TrendingUpIcon, UserIcon } from './Icons';
import { IdleWarningModal } from './IdleWarningModal';
import { LanguageSwitcher } from './LanguageSwitcher';
import { LogoutConfirmModal } from './LogoutConfirmModal';
import { SyncStatusChip } from './SyncStatusChip';

export function AgentLayout({ children }) {
  const { logout } = useAuth();
  const { hasUnsyncedItems, pendingCount, rejectedCount } = useOffline();
  const { t } = useT();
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
        <Link to="/agent" className="brand-mark" aria-label={t('common.brandHome')}>
          <span className="brand-tile" aria-hidden="true">R</span>
          <span className="brand-mark__text">{t('common.appName')}</span>
        </Link>
        <div className="top-bar__actions">
          <LanguageSwitcher compact id="agent-lang-switcher" />
          <SyncStatusChip />
          <button type="button" className="btn btn--quiet" onClick={handleLogoutClick}>
            {t('common.logOut')}
          </button>
        </div>
      </header>

      <main className="page-main">{children}</main>

      <nav className="bottom-nav bottom-nav--four" aria-label={t('common.primaryNav')}>
        <NavLink to="/agent" end className="bottom-nav__link">
          <ListIcon />
          <span>{t('nav.worklist')}</span>
        </NavLink>
        <NavLink to="/agent/sync" className="bottom-nav__link">
          <RefreshIcon size={20} />
          <span>{pendingCount > 0 ? t('nav.syncWithCount', { count: pendingCount }) : t('nav.sync')}</span>
        </NavLink>
        <NavLink to="/agent/progress" className="bottom-nav__link">
          <TrendingUpIcon />
          <span>{t('nav.progress')}</span>
        </NavLink>
        <NavLink to="/agent/profile" className="bottom-nav__link">
          <UserIcon />
          <span>{t('nav.profile')}</span>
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
