import { useEffect, useState, type FormEvent } from 'react'
import { TopBar } from '../components/TopBar'
import { api, localDateTime } from '../lib/api'
import { copy } from '../lib/i18n'
import type { CustomerAccountDashboard, Language } from '../lib/types'

const ACCOUNT_TOKEN_KEY = 'mawid-account-token'

export function AccountPage() {
  const [language, setLanguage] = useState<Language>('ar')
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [username, setUsername] = useState('')
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [token, setToken] = useState(() => sessionStorage.getItem(ACCOUNT_TOKEN_KEY) ?? '')
  const [dashboard, setDashboard] = useState<CustomerAccountDashboard | null>(null)
  const [currentTime, setCurrentTime] = useState(0)
  const [dashboardLoading, setDashboardLoading] = useState(
    () => Boolean(sessionStorage.getItem(ACCOUNT_TOKEN_KEY)),
  )
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const t = copy[language]
  const statusLabels: Record<string, string> = {
    confirmed: t.confirmed,
    attended: t.attended,
    no_show: t.no_show,
    cancelled: t.cancelled,
  }
  const upcomingBookings = dashboard?.bookings
    .filter((booking) => booking.status === 'confirmed' && Date.parse(booking.appointment_at) >= currentTime)
    .sort((a, b) => Date.parse(a.appointment_at) - Date.parse(b.appointment_at)) ?? []
  const previousBookings = dashboard?.bookings
    .filter((booking) => booking.status !== 'confirmed' || Date.parse(booking.appointment_at) < currentTime)
    .sort((a, b) => Date.parse(b.appointment_at) - Date.parse(a.appointment_at)) ?? []

  useEffect(() => {
    if (!token) return
    let active = true
    api.accountBookings(token)
      .then((result) => {
        if (active) {
          setDashboard(result)
          setCurrentTime(Date.now())
        }
      })
      .catch((cause: unknown) => {
        if (!active) return
        sessionStorage.removeItem(ACCOUNT_TOKEN_KEY)
        setToken('')
        setDashboard(null)
        setCurrentTime(0)
        setDashboardLoading(false)
        setError(cause instanceof Error ? cause.message : String(cause))
      })
      .finally(() => {
        if (active) setDashboardLoading(false)
      })
    return () => {
      active = false
    }
  }, [token])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      const credentials = mode === 'register'
        ? await api.registerAccount({
          username: username.trim(),
          name: name.trim(),
          phone: phone.trim(),
          password,
        })
        : await api.loginAccount({ username: username.trim(), password })
      sessionStorage.setItem(ACCOUNT_TOKEN_KEY, credentials.access_token)
      if (new URLSearchParams(window.location.search).get('next') === '/') {
        window.location.assign('/')
        return
      }
      setPassword('')
      setDashboardLoading(true)
      setToken(credentials.access_token)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setLoading(false)
    }
  }

  function logout() {
    sessionStorage.removeItem(ACCOUNT_TOKEN_KEY)
    setToken('')
    setDashboard(null)
    setDashboardLoading(false)
    setUsername('')
    setName('')
    setPhone('')
    setPassword('')
    setError('')
  }

  async function updatePhone(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      setDashboard(await api.updateAccountPhone(phone.trim(), token))
      setCurrentTime(Date.now())
      setPhone('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setLoading(false)
    }
  }

  async function refreshBookings() {
    setLoading(true)
    setError('')
    try {
      setDashboard(await api.accountBookings(token))
      setCurrentTime(Date.now())
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div dir={language === 'ar' ? 'rtl' : 'ltr'} className="min-h-screen bg-[#f4f8f8] text-slate-800">
      <TopBar
        language={language}
        toggleLanguage={() => setLanguage((current) => current === 'ar' ? 'en' : 'ar')}
        title={t.brand}
        subtitle={t.customerLogin}
        navHref="/"
        navLabel={t.book}
      />
      <main className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-8 sm:py-12">
        <header>
          <span className="eyebrow">CUSTOMER ACCOUNT</span>
          <h1 className="mt-3 text-3xl font-bold text-slate-950">{t.accountTitle}</h1>
          <p className="mt-2 text-sm leading-7 text-slate-500">{t.accountIntro}</p>
        </header>

        {error && <div className="alert-error" role="alert">{error}</div>}

        {!token ? (
          <section className="card mx-auto max-w-xl overflow-hidden">
            <div className="flex border-b border-slate-100 p-2">
              <button
                type="button"
                className={`tab-button flex-1 ${mode === 'login' ? 'tab-button-active' : ''}`}
                onClick={() => { setMode('login'); setError('') }}
              >
                {t.accountLogin}
              </button>
              <button
                type="button"
                className={`tab-button flex-1 ${mode === 'register' ? 'tab-button-active' : ''}`}
                onClick={() => { setMode('register'); setError('') }}
              >
                {t.accountRegister}
              </button>
            </div>
            <form className="space-y-5 p-6 sm:p-8" onSubmit={submit}>
              <label className="field">
                <span>{t.username}</span>
                <input
                  autoComplete="username"
                  minLength={3}
                  maxLength={40}
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  required
                />
              </label>
              {mode === 'register' && (
                <label className="field">
                  <span>{t.fullName}</span>
                  <input
                    autoComplete="name"
                    minLength={2}
                    maxLength={120}
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    required
                  />
                </label>
              )}
              {mode === 'register' && (
                <label className="field">
                  <span>{t.phone}</span>
                  <input
                    autoComplete="tel"
                    minLength={5}
                    maxLength={40}
                    type="tel"
                    value={phone}
                    onChange={(event) => setPhone(event.target.value)}
                    required
                  />
                </label>
              )}
              <label className="field">
                <span>{t.password}</span>
                <input
                  autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
                  minLength={mode === 'register' ? 10 : 1}
                  maxLength={128}
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  required
                />
              </label>
              {mode === 'register' && (
                <p className="text-xs leading-6 text-slate-500">{t.accountBookingNote}</p>
              )}
              <button className="button button-primary w-full" type="submit" disabled={loading}>
                {loading ? t.loading : mode === 'register' ? t.createAccount : t.accountLogin}
              </button>
            </form>
          </section>
        ) : (loading || dashboardLoading) && !dashboard ? (
          <section className="card p-8 text-center"><p>{t.loading}</p></section>
        ) : dashboard ? (
          <>
            {!dashboard.phone && (
              <section className="card mx-auto max-w-xl space-y-4 p-6">
                <div>
                  <h2 className="font-bold text-slate-900">{t.accountPhoneMissing}</h2>
                  <p className="mt-2 text-sm leading-6 text-slate-500">{t.accountPhoneUpdateIntro}</p>
                </div>
                <form className="flex flex-col gap-3 sm:flex-row sm:items-end" onSubmit={updatePhone}>
                  <label className="field flex-1">
                    <span>{t.phone}</span>
                    <input
                      autoComplete="tel"
                      minLength={5}
                      maxLength={40}
                      type="tel"
                      value={phone}
                      onChange={(event) => setPhone(event.target.value)}
                      required
                    />
                  </label>
                  <button className="button button-primary" type="submit" disabled={loading}>
                    {loading ? t.loading : t.updateAccountPhone}
                  </button>
                </form>
              </section>
            )}
            <section className="card flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-sm text-slate-500">{dashboard.username}</p>
                <h2 className="mt-1 text-xl font-bold text-slate-900">{dashboard.name}</h2>
              </div>
              <button className="button button-outline" type="button" onClick={logout}>{t.logout}</button>
            </section>
            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label={t.accountBookings}>
              <article className="metric-card bg-white">
                <span>{t.bookingCount}</span>
                <strong>{dashboard.bookings.length}</strong>
              </article>
              <article className="metric-card bg-white">
                <span>{t.upcomingCount}</span>
                <strong>{upcomingBookings.length}</strong>
              </article>
              <article className="metric-card bg-white">
                <span>{t.attendedCount}</span>
                <strong>{dashboard.bookings.filter((booking) => booking.status === 'attended').length}</strong>
              </article>
              <article className="metric-card bg-white">
                <span>{t.noShowCount}</span>
                <strong>{dashboard.bookings.filter((booking) => booking.status === 'no_show').length}</strong>
              </article>
            </section>
            <section className="card overflow-hidden">
              <div className="flex flex-col gap-3 border-b border-slate-100 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
                <h2 className="font-bold text-slate-900">{t.upcomingAppointments}</h2>
                <button className="button button-outline" type="button" onClick={refreshBookings} disabled={loading}>
                  {loading ? t.loading : t.refreshBookings}
                </button>
              </div>
              <div className="border-b border-slate-100 px-5 pb-4">
                <p className="mt-1 text-xs leading-6 text-slate-500">{t.accountBookingNote}</p>
              </div>
              {upcomingBookings.length ? (
                <div className="divide-y divide-slate-100">
                  {upcomingBookings.map((booking, index) => (
                    <article key={booking.id} className={`flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between ${index === 0 ? 'bg-teal-50/50' : ''}`}>
                      <div>
                        {index === 0 && <span className="eyebrow">{t.nextAppointment}</span>}
                        <h3 className="font-semibold text-slate-900">{booking.service_name}</h3>
                        <p className="mt-1 text-sm text-slate-600">{booking.provider_name} · {booking.branch_name}</p>
                        <p className="mt-1 text-sm text-slate-500">
                          {localDateTime(booking.appointment_at, language, booking.timezone)}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-xs text-slate-500">{t.currentBookingStatus}</span>
                        <span className={`status-pill status-${booking.status}`}>
                          {statusLabels[booking.status] ?? booking.status}
                        </span>
                      </div>
                    </article>
                  ))}
                </div>
              ) : (
                <div className="empty-state">{t.noUpcomingAppointments}</div>
              )}
            </section>
            <section className="card overflow-hidden">
              <div className="border-b border-slate-100 px-5 py-4">
                <h2 className="font-bold text-slate-900">{t.previousAppointments}</h2>
              </div>
              {previousBookings.length ? (
                <div className="divide-y divide-slate-100">
                  {previousBookings.map((booking) => (
                    <article key={booking.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
                      <div>
                        <h3 className="font-semibold text-slate-900">{booking.service_name}</h3>
                        <p className="mt-1 text-sm text-slate-600">{booking.provider_name} · {booking.branch_name}</p>
                        <p className="mt-1 text-sm text-slate-500">
                          {localDateTime(booking.appointment_at, language, booking.timezone)}
                        </p>
                      </div>
                      <span className={`status-pill status-${booking.status}`}>
                        {statusLabels[booking.status] ?? booking.status}
                      </span>
                    </article>
                  ))}
                </div>
              ) : (
                <div className="empty-state">{t.noPreviousAppointments}</div>
              )}
            </section>
          </>
        ) : null}
      </main>
      <footer className="border-t border-slate-200 bg-white px-5 py-6 text-center text-xs text-slate-400">{t.safeData}</footer>
    </div>
  )
}
