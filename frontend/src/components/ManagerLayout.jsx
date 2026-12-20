import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useT } from '../i18n';
import { formatRole } from '../utils/format';
import {
  AlertIcon,
  AwardIcon,
  BookOpenIcon,
  CloseIcon,
  ListIcon,
  LockIcon,
  MapIcon,
  MenuIcon,
  MessageSquareIcon,
  OverviewIcon,
  RouteIcon,
  ScaleIcon,
  SlidersIcon,
  UploadIcon,
} from './Icons';
import { IdleWarningModal } from './IdleWarningModal';
import { LanguageSwitcher } from './LanguageSwitcher';

const NAV_ITEMS = [
  { to: '/overview', labelKey: 'nav.overview', Icon: OverviewIcon },
  { to: '/map', labelKey: 'nav.liveMap', Icon: MapIcon },
  { to: '/sentiment', labelKey: 'nav.sentiment', Icon: MessageSquareIcon },
  { to: '/cases', labelKey: 'nav.cases', Icon: ListIcon },
  { to: '/agents', labelKey: 'nav.agents', Icon: AwardIcon },
  { to: '/intake', labelKey: 'nav.intake', Icon: UploadIcon },
  { to: '/allocation', labelKey: 'nav.allocation', Icon: RouteIcon },
  { to: '/escalations', labelKey: 'nav.escalations', Icon: AlertIcon },
  { to: '/disputes', labelKey: 'nav.disputes', Icon: ScaleIcon },
  { to: '/learning', labelKey: 'nav.learning', Icon: BookOpenIcon, readOnlyForL2: true },
  { to: '/audit', labelKey: 'nav.audit', Icon: LockIcon },
  { to: '/settings', labelKey: 'nav.settings', Icon: SlidersIcon, readOnlyForL2: true },
];

export function ManagerLayout({ children }) {
  const { user, logout } = useAuth();
  const { t } = useT();
  const navigate = useNavigate();
  const [navOpen, setNavOpen] = useState(false);

  const isL2 = user?.role === 'L2_MANAGER';

  const handleLogout = async () => {
    await logout('');
    navigate('/login', { replace: true });
  };

  return (
    <div className="mgr-shell">
      <aside
        className={`mgr-sidebar ${navOpen ? 'mgr-sidebar--open' : ''}`}
        aria-label={t('common.managerWorkspaceNav')}
      >
        <div className="mgr-sidebar__brand-row">
          <Link
            to="/overview"
            className="brand-mark"
            aria-label={t('common.managerHome')}
            onClick={() => setNavOpen(false)}
          >
            <span className="brand-tile" aria-hidden="true">R</span>
            <span>{t('common.appName')}</span>
          </Link>
          <button
            type="button"
            className="icon-btn mgr-sidebar__close"
            aria-label={t('common.closeNav')}
            onClick={() => setNavOpen(false)}
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <nav className="mgr-nav" aria-label={t('common.primaryNav')}>
          {NAV_ITEMS.map(({ to, labelKey, Icon, readOnlyForL2 }) => (
            <NavLink
              key={to}
              to={to}
              className="mgr-nav__link"
              onClick={() => setNavOpen(false)}
            >
              <span className="mgr-nav__icon"><Icon size={18} /></span>
              <span className="mgr-nav__label">{t(labelKey)}</span>
              {readOnlyForL2 && isL2 && (
                <span className="mgr-nav__hint" title={t('common.readOnlyForL2')}>
                  <LockIcon size={12} />
                  <span>{t('common.readOnly')}</span>
                </span>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="mgr-sidebar__footer">
          <p className="mgr-sidebar__note">{t('nav.maskedViewNote')}</p>
        </div>
      </aside>

      {navOpen && (
        <div
          className="mgr-sidebar-backdrop"
          aria-hidden="true"
          onClick={() => setNavOpen(false)}
        />
      )}

      <div className="mgr-workspace">
        <header className="mgr-topbar">
          <div className="mgr-topbar__left">
            <button
              type="button"
              className="icon-btn mgr-menu-btn"
              aria-label={t('common.openNav')}
              aria-expanded={navOpen}
              onClick={() => setNavOpen(true)}
            >
              <MenuIcon size={20} />
            </button>
            <span className="mgr-topbar__title">{t('nav.operationsConsole')}</span>
          </div>

          <div className="mgr-topbar__right">
            <LanguageSwitcher id="mgr-lang-switcher" />
            <div className="mgr-user">
              <span className="mgr-user__name">{user?.full_name || user?.username}</span>
              <span className="mgr-user__role">{formatRole(user?.role)}</span>
            </div>
            <button type="button" className="btn btn--quiet" onClick={handleLogout}>
              {t('common.logOut')}
            </button>
          </div>
        </header>

        <main className="mgr-main">
          <div className="mgr-container">{children}</div>
        </main>
      </div>

      <IdleWarningModal />
    </div>
  );
}
