import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { LanguageSwitcher } from '../components/LanguageSwitcher';
import { LogoutConfirmModal } from '../components/LogoutConfirmModal';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { useT } from '../i18n';
import { formatRole } from '../utils/format';

export function ProfilePage() {
  const { user, logout } = useAuth();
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
    <>
      <header className="detail-header">
        <h1 className="detail-title">{user?.full_name || user?.username}</h1>
        <p className="detail-sub">{formatRole(user?.role)}</p>
      </header>

      <section className="detail-section" aria-labelledby="account-info-heading">
        <h2 id="account-info-heading" className="section-heading">{t('profile.heading')}</h2>
        <dl className="kv-list">
          <div className="kv-item">
            <dt>{t('profile.username')}</dt>
            <dd>{user?.username}</dd>
          </div>
          <div className="kv-item">
            <dt>{t('profile.role')}</dt>
            <dd>{formatRole(user?.role)}</dd>
          </div>
        </dl>
      </section>

      <section className="detail-section" aria-labelledby="profile-lang-heading">
        <h2 id="profile-lang-heading" className="section-heading">{t('profile.languageHeading')}</h2>
        <LanguageSwitcher id="profile-lang-switcher" />
        <p className="field__helper">{t('profile.languageHelper')}</p>
      </section>

      <section className="detail-section" aria-labelledby="pins-heading">
        <h2 id="pins-heading" className="section-heading">{t('profile.assignedPins')}</h2>
        {user?.pin_codes?.length ? (
          <ul className="pin-list">
            {user.pin_codes.map((pin) => (
              <li key={pin} className="pin-item num">{pin}</li>
            ))}
          </ul>
        ) : (
          <p className="home-subtitle">{t('profile.noPins')}</p>
        )}
      </section>

      <button type="button" className="btn btn--secondary btn--full" onClick={handleLogoutClick}>
        {t('common.logOut')}
      </button>

      <LogoutConfirmModal
        open={confirmLogoutOpen}
        pendingCount={pendingCount}
        rejectedCount={rejectedCount}
        onCancel={() => setConfirmLogoutOpen(false)}
        onConfirm={performLogout}
      />
    </>
  );
}
