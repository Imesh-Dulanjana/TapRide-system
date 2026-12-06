import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './lib/auth'
import { ROLE_HOME } from './lib/types'
import AppShell, { RequireRole } from './components/AppShell'
import ConnectionBanner from './components/ConnectionBanner'
import { Spinner } from './components/ui'
import LandingPage from './pages/LandingPage'
import AuthPage from './pages/auth/AuthPage'
import AccountPage, { ForcedPasswordChange } from './pages/AccountPage'
import PublicRoutesPage from './pages/PublicRoutesPage'
import ScanPage from './pages/passenger/ScanPage'
import JourneyDetailPage from './pages/passenger/JourneyDetailPage'
import ProfilePage from './pages/passenger/ProfilePage'
import ConductorHome from './pages/conductor/ConductorHome'
import BusQrPage from './pages/conductor/BusQrPage'
import AssistPage from './pages/conductor/AssistPage'
import CashTicketPage from './pages/conductor/CashTicketPage'
import DriverHome from './pages/driver/DriverHome'

function ChangePasswordRoute() {
  const { user, checking } = useAuth()
  if (checking) return <Spinner />
  if (!user) return <Navigate to="/login" replace />
  if (!user.must_change_password) return <Navigate to={ROLE_HOME[user.role]} replace />
  return <ForcedPasswordChange />
}

function Shell() {
  return (
    <>
      <ConnectionBanner />
      <AppShell />
    </>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<AuthPage mode="login" />} />
          <Route path="/register" element={<AuthPage mode="register" />} />
          <Route path="/register/owner" element={<AuthPage mode="register-owner" />} />
          <Route path="/forgot-password" element={<AuthPage mode="forgot" />} />
          <Route path="/change-password" element={<ChangePasswordRoute />} />
          <Route path="/routes" element={<PublicRoutesPage />} />

          <Route element={<RequireRole roles={['passenger']} />}>
            <Route element={<Shell />}>
              <Route path="/passenger/scan" element={<ScanPage />} />
              <Route path="/passenger/journeys/:id" element={<JourneyDetailPage />} />
              <Route path="/passenger/profile" element={<ProfilePage />} />
            </Route>
          </Route>

          <Route element={<RequireRole roles={['conductor']} />}>
            <Route element={<Shell />}>
              <Route path="/conductor" element={<ConductorHome />} />
              <Route path="/conductor/bus-qr" element={<BusQrPage />} />
              <Route path="/conductor/assist" element={<AssistPage />} />
              <Route path="/conductor/cash" element={<CashTicketPage />} />
              <Route path="/conductor/account" element={<AccountPage />} />
            </Route>
          </Route>

          <Route element={<RequireRole roles={['driver']} />}>
            <Route element={<Shell />}>
              <Route path="/driver" element={<DriverHome />} />
              <Route path="/driver/account" element={<AccountPage />} />
            </Route>
          </Route>

          <Route element={<RequireRole roles={['owner']} />}>
            <Route element={<Shell />}>
              <Route path="/owner/account" element={<AccountPage />} />
            </Route>
          </Route>

          <Route element={<RequireRole roles={['admin']} />}>
            <Route element={<Shell />}>
              <Route path="/admin/account" element={<AccountPage />} />
            </Route>
          </Route>

          {/* Old links from earlier sprints */}
          <Route path="/owner/dashboard" element={<Navigate to="/owner" replace />} />
          <Route path="/journey-history" element={<Navigate to="/passenger/history" replace />} />
          <Route path="/conductor/scanner" element={<Navigate to="/conductor/assist" replace />} />
          <Route path="/conductor/dashboard" element={<Navigate to="/conductor" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
