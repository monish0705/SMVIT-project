import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { PWAProvider } from './context/PWAContext';
import { Layout } from './components/Layout';
import { OverviewDashboard } from './pages/OverviewDashboard';
import { LiveIncidentMap } from './pages/LiveIncidentMap';
import { IncidentQueue } from './pages/IncidentQueue';
import { IncidentDetails } from './pages/IncidentDetails';
import { ReportSubmission } from './pages/ReportSubmission';
import { ReviewCentre } from './pages/ReviewCentre';
import { WorkOrders } from './pages/WorkOrders';
import { OperationsCopilot } from './pages/OperationsCopilot';
import { SettingsPage } from './pages/SettingsPage';
import { CitizenPortal } from './pages/CitizenPortal';
import { CitizenMyReports } from './pages/CitizenMyReports';
import { CitizenProfile } from './pages/CitizenProfile';
import { InspectorHub } from './pages/InspectorHub';
import { InspectorHistory } from './pages/InspectorHistory';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { AdminUserManagement } from './pages/AdminUserManagement';

import { UserRole } from './types';

// Dynamic Home View based on Active Role
const HomeViewDispatcher: React.FC = () => {
  const { role } = useAuth();
  if (role === 'citizen') return <CitizenPortal />;
  if (role === 'field_inspector') return <InspectorHub />;
  return <OverviewDashboard />;
};

const RoleGuard: React.FC<{ allowed: UserRole[]; children: React.ReactNode }> = ({ allowed, children }) => {
  const { role, isDemoMode } = useAuth();
  if (isDemoMode || allowed.includes(role)) {
    return <>{children}</>;
  }
  return (
    <div className="max-w-lg mx-auto mt-10 bg-white border border-[#DDE4EC] rounded-2xl p-6 text-center space-y-3 shadow-sm">
      <h2 className="text-base font-bold text-[#263746]">Authorized Municipal Role Required</h2>
      <p className="text-xs text-[#5A6B7C]">
        This operations workspace requires an authenticated{' '}
        <span className="font-semibold text-[#263746]">{allowed.map(r => r.replace(/_/g, ' ')).join(', ')}</span>{' '}
        account. Use the <strong>Sign In</strong> button in the header to sign in with staff credentials.
      </p>
    </div>
  );
};

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <PWAProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<Layout />}>
              <Route path="/" element={<HomeViewDispatcher />} />
              <Route path="/map" element={<LiveIncidentMap />} />
              <Route path="/queue" element={<RoleGuard allowed={['operator', 'field_inspector', 'admin']}><IncidentQueue /></RoleGuard>} />
              <Route path="/incidents/:id" element={<IncidentDetails />} />
              <Route path="/report" element={<ReportSubmission />} />
              <Route path="/my-reports" element={<CitizenMyReports />} />
              <Route path="/profile" element={<CitizenProfile />} />
              <Route path="/history" element={<RoleGuard allowed={['field_inspector', 'operator', 'admin']}><InspectorHistory /></RoleGuard>} />
              <Route path="/reviews" element={<RoleGuard allowed={['operator', 'field_inspector', 'admin']}><ReviewCentre /></RoleGuard>} />
              <Route path="/work-orders" element={<RoleGuard allowed={['operator', 'field_inspector', 'admin']}><WorkOrders /></RoleGuard>} />
              <Route path="/analytics" element={<RoleGuard allowed={['operator', 'admin']}><AnalyticsPage /></RoleGuard>} />
              <Route path="/copilot" element={<RoleGuard allowed={['operator', 'admin']}><OperationsCopilot /></RoleGuard>} />
              <Route path="/settings" element={<RoleGuard allowed={['operator', 'admin']}><SettingsPage /></RoleGuard>} />
              <Route path="/users" element={<RoleGuard allowed={['admin']}><AdminUserManagement /></RoleGuard>} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </PWAProvider>
    </AuthProvider>
  );
};

export default App;
