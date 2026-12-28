import { AdminPage } from './AdminPage'
import { AccountPage } from './AccountPage'
import { PatientPage } from './PatientPage'

export default function App() {
  const path = window.location.pathname.replace(/\/+$/, '')
  if (path === '/admin') return <AdminPage />
  if (path === '/login') return <AccountPage />
  return <PatientPage />
}
