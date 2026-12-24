import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AgentLayout } from './components/AgentLayout';
import { ManagerLayout } from './components/ManagerLayout';
import { RouteGuard } from './components/RouteGuard';
import { ScrollToTop } from './components/ScrollToTop';
import { AuthProvider, useAuth } from './context/AuthContext';
import { OfflineProvider } from './context/OfflineContext';
import { LanguageProvider, useT } from './i18n';
import { AgentHomePage } from './pages/AgentHomePage';
import { AgentProgressPage } from './pages/AgentProgressPage';
import { CaseDetailPage } from './pages/CaseDetailPage';
import { LoginPage } from './pages/LoginPage';
import { RoutePlanPage } from './pages/RoutePlanPage';
import { SyncPage } from './pages/SyncPage';
import { AgentsPage } from './pages/manager/AgentsPage';
import { AgentTrailPage } from './pages/manager/AgentTrailPage';
import { AllocationPage } from './pages/manager/AllocationPage';
import { AuditPage } from './pages/manager/AuditPage';
import { CasesPage } from './pages/manager/CasesPage';
import { DisputesPage } from './pages/manager/DisputesPage';
import { EscalationsPage } from './pages/manager/EscalationsPage';
import { IntakePage } from './pages/manager/IntakePage';
import { LearningPage } from './pages/manager/LearningPage';
import { LiveMapPage } from './pages/manager/LiveMapPage';
import { OverviewPage } from './pages/manager/OverviewPage';
import { SentimentPage } from './pages/manager/SentimentPage';
import { SettingsPage } from './pages/manager/SettingsPage';
import { PayPage } from './pages/PayPage';
import { ProfilePage } from './pages/ProfilePage';
import { getHomePathForRole } from './utils/format';

const MANAGER_ROLES = ['L2_MANAGER', 'L1_MANAGER', 'EXECUTIVE'];

function ManagerPage({ children }) {
  return (
    <RouteGuard allowedRoles={MANAGER_ROLES}>
      <ManagerLayout>{children}</ManagerLayout>
    </RouteGuard>
  );
}

function RootRedirect() {
  const { isAuthenticated, initializing, user } = useAuth();
  const { t } = useT();
  if (initializing) {
    return (
      <main className="login-shell">
        <p className="home-subtitle" role="status">{t('common.checkingSession')}</p>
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
    <LanguageProvider>
      <AuthProvider>
        <OfflineProvider>
        <BrowserRouter>
          <ScrollToTop />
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
            path="/agent/route"
            element={
              <RouteGuard allowedRoles={['AGENT']}>
                <AgentLayout>
                  <RoutePlanPage />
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
            path="/agent/progress"
            element={
              <RouteGuard allowedRoles={['AGENT']}>
                <AgentLayout>
                  <AgentProgressPage />
                </AgentLayout>
              </RouteGuard>
            }
          />
          <Route
            path="/agent/sync"
            element={
              <RouteGuard allowedRoles={['AGENT']}>
                <AgentLayout>
                  <SyncPage />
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

          <Route path="/overview" element={<ManagerPage><OverviewPage /></ManagerPage>} />
          <Route path="/map" element={<ManagerPage><LiveMapPage /></ManagerPage>} />
          <Route path="/sentiment" element={<ManagerPage><SentimentPage /></ManagerPage>} />
          <Route path="/map/trail" element={<ManagerPage><AgentTrailPage /></ManagerPage>} />
          <Route path="/cases" element={<ManagerPage><CasesPage /></ManagerPage>} />
          <Route path="/agents" element={<ManagerPage><AgentsPage /></ManagerPage>} />
          <Route path="/intake" element={<ManagerPage><IntakePage /></ManagerPage>} />
          <Route path="/allocation" element={<ManagerPage><AllocationPage /></ManagerPage>} />
          <Route path="/escalations" element={<ManagerPage><EscalationsPage /></ManagerPage>} />
          <Route path="/disputes" element={<ManagerPage><DisputesPage /></ManagerPage>} />
          <Route path="/learning" element={<ManagerPage><LearningPage /></ManagerPage>} />
          <Route path="/audit" element={<ManagerPage><AuditPage /></ManagerPage>} />
          <Route path="/settings" element={<ManagerPage><SettingsPage /></ManagerPage>} />

          <Route
            path="/dashboard"
            element={
              <RouteGuard allowedRoles={MANAGER_ROLES}>
                <Navigate to="/overview" replace />
              </RouteGuard>
            }
          />

          <Route path="*" element={<RootRedirect />} />
        </Routes>
        </BrowserRouter>
        </OfflineProvider>
      </AuthProvider>
    </LanguageProvider>
  );
}

export default App;
