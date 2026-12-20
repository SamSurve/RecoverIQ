import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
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

const NAV_ITEMS = [
  { to: '/overview', label: 'Overview', Icon: OverviewIcon },
  { to: '/map', label: 'Live map', Icon: MapIcon },
  { to: '/sentiment', label: 'Sentiment', Icon: MessageSquareIcon },
  { to: '/cases', label: 'Cases', Icon: ListIcon },
  { to: '/agents', label: 'Agents', Icon: AwardIcon },
  { to: '/intake', label: 'Intake', Icon: UploadIcon },
  { to: '/allocation', label: 'Allocation', Icon: RouteIcon },
  { to: '/escalations', label: 'Escalations', Icon: AlertIcon },
  { to: '/disputes', label: 'Disputes', Icon: ScaleIcon },
  { to: '/learning', label: 'Learning', Icon: BookOpenIcon, readOnlyForL2: true },
  { to: '/audit', label: 'Audit', Icon: LockIcon },
  { to: '/settings', label: 'Settings', Icon: SlidersIcon, readOnlyForL2: true },
];

export function ManagerLayout({ children }) {
  const { user, logout } = useAuth();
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
        aria-label="Manager workspace navigation"
      >
        <div className="mgr-sidebar__brand-row">
          <Link
            to="/overview"
            className="brand-mark"
            aria-label="RecoverIQ manager home"
            onClick={() => setNavOpen(false)}
          >
            <span className="brand-tile" aria-hidden="true">R</span>
            <span>RecoverIQ</span>
          </Link>
          <button
            type="button"
            className="icon-btn mgr-sidebar__close"
            aria-label="Close navigation"
            onClick={() => setNavOpen(false)}
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <nav className="mgr-nav" aria-label="Primary navigation">
          {NAV_ITEMS.map(({ to, label, Icon, readOnlyForL2 }) => (
            <NavLink
              key={to}
              to={to}
              className="mgr-nav__link"
              onClick={() => setNavOpen(false)}
            >
              <span className="mgr-nav__icon"><Icon size={18} /></span>
              <span className="mgr-nav__label">{label}</span>
              {readOnlyForL2 && isL2 && (
                <span className="mgr-nav__hint" title="Read-only for L2 Manager">
                  <LockIcon size={12} />
                  <span>Read only</span>
                </span>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="mgr-sidebar__footer">
          <p className="mgr-sidebar__note">Masked view active. Payments settle only on gateway confirmation.</p>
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
              aria-label="Open navigation"
              aria-expanded={navOpen}
              onClick={() => setNavOpen(true)}
            >
              <MenuIcon size={20} />
            </button>
            <span className="mgr-topbar__title">Operations console</span>
          </div>

          <div className="mgr-topbar__right">
            <div className="mgr-user">
              <span className="mgr-user__name">{user?.full_name || user?.username}</span>
              <span className="mgr-user__role">{formatRole(user?.role)}</span>
            </div>
            <button type="button" className="btn btn--quiet" onClick={handleLogout}>
              Log out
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
