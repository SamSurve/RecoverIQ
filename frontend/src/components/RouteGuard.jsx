import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useT } from '../i18n';
import { getHomePathForRole } from '../utils/format';

export function RouteGuard({ allowedRoles, children }) {
  const { isAuthenticated, initializing, user } = useAuth();
  const { t } = useT();
  const location = useLocation();

  if (initializing) {
    return (
      <main className="login-shell">
        <p className="home-subtitle" role="status">{t('common.checkingSession')}</p>
      </main>
    );
  }

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (Array.isArray(allowedRoles) && allowedRoles.length > 0 && !allowedRoles.includes(user.role)) {
    return <Navigate to={getHomePathForRole(user.role)} replace />;
  }

  return children;
}
