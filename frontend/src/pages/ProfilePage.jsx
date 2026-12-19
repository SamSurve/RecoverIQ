import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { formatRole } from '../utils/format';

export function ProfilePage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout('');
    navigate('/login', { replace: true });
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

      <button type="button" className="btn btn--secondary btn--full" onClick={handleLogout}>
        Log out
      </button>
    </>
  );
}
