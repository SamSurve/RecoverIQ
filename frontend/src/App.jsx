import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AgentLayout } from './components/AgentLayout';
import { RouteGuard } from './components/RouteGuard';
import { AuthProvider, useAuth } from './context/AuthContext';
import { AgentHomePage } from './pages/AgentHomePage';
import { CaseDetailPage } from './pages/CaseDetailPage';
import { ComingSoonPage } from './pages/ComingSoonPage';
import { LoginPage } from './pages/LoginPage';
import { PayPage } from './pages/PayPage';
import { ProfilePage } from './pages/ProfilePage';
import { getHomePathForRole } from './utils/format';

function RootRedirect() {
  const { isAuthenticated, initializing, user } = useAuth();
  if (initializing) {
    return (
      <main className="login-shell">
        <p className="home-subtitle" role="status">Checking session…</p>
      </main>
    );
  }
  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />;
  }
  return <Navigate to={getHomePathForRole(user.role)} replace />;
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<RootRedirect />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/pay/:token" element={<PayPage />} />

          <Route
            path="/agent"
            element={
              <RouteGuard allowedRoles={['AGENT']}>
                <AgentLayout>
                  <AgentHomePage />
                </AgentLayout>
              </RouteGuard>
            }
          />
          <Route
            path="/agent/cases/:id"
            element={
              <RouteGuard allowedRoles={['AGENT']}>
                <AgentLayout>
                  <CaseDetailPage />
                </AgentLayout>
              </RouteGuard>
            }
          />
          <Route
            path="/agent/profile"
            element={
              <RouteGuard allowedRoles={['AGENT']}>
                <AgentLayout>
                  <ProfilePage />
                </AgentLayout>
              </RouteGuard>
            }
          />

          <Route
            path="/dashboard"
            element={
              <RouteGuard allowedRoles={['L2_MANAGER', 'L1_MANAGER', 'EXECUTIVE']}>
                <ComingSoonPage />
              </RouteGuard>
            }
          />

          <Route path="*" element={<RootRedirect />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
