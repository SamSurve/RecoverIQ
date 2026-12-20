import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { LogoutConfirmModal } from '../components/LogoutConfirmModal';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { formatRole } from '../utils/format';

export function ProfilePage() {
  const { user, logout } = useAuth();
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
    <>
      <header className="detail-header">
        <h1 className="detail-title">{user?.full_name || user?.username}</h1>
        <p className="detail-sub">{formatRole(user?.role)}</p>
      </header>

      <section className="detail-section" aria-labelledby="account-info-heading">
        <h2 id="account-info-heading" className="section-heading">Profile</h2>
        <dl className="kv-list">
          <div className="kv-item">
            <dt>Username</dt>
            <dd>{user?.username}</dd>
          </div>
          <div className="kv-item">
            <dt>Role</dt>
            <dd>{formatRole(user?.role)}</dd>
          </div>
        </dl>
      </section>

      <section className="detail-section" aria-labelledby="pins-heading">
        <h2 id="pins-heading" className="section-heading">Assigned pin codes</h2>
        {user?.pin_codes?.length ? (
          <ul className="pin-list">
            {user.pin_codes.map((pin) => (
              <li key={pin} className="pin-item num">{pin}</li>
            ))}
          </ul>
        ) : (
          <p className="home-subtitle">No pin codes assigned.</p>
        )}
      </section>

      <button type="button" className="btn btn--secondary btn--full" onClick={handleLogoutClick}>
        Log out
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
