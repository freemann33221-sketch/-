import { useEffect, useState, type FormEvent } from 'react'
import { AdminDashboard, type AdminPanel } from '../components/AdminDashboard'
import { TopBar } from '../components/TopBar'
import { api } from '../lib/api'
import { copy } from '../lib/i18n'
import type { AdminSnapshot, Institution, Language, WhatsAppContactSettings } from '../lib/types'

export function AdminPage() {
  const [language, setLanguage] = useState<Language>('ar')
  const [institution, setInstitution] = useState<Institution | null>(null)
  const [keyInput, setKeyInput] = useState('')
  const [adminKey, setAdminKey] = useState('')
  const [snapshot, setSnapshot] = useState<AdminSnapshot | null>(null)
  const [contactSettings, setContactSettings] = useState<WhatsAppContactSettings | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [adminPanel, setAdminPanel] = useState<AdminPanel>('bookings')
  const t = copy[language]

  useEffect(() => {
    api.institutions()
      .then((institutions) => setInstitution(institutions[0] ?? null))
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : String(cause)))
  }, [])

  async function enterAdmin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!institution || !keyInput.trim()) return
    setLoading(true)
    setError('')
    try {
      const key = keyInput.trim()
      const [dashboard, whatsappSettings] = await Promise.all([
        api.dashboard(institution.id, key),
        api.contactSettings(key),
      ])
      setSnapshot(dashboard)
      setContactSettings(whatsappSettings)
      setAdminKey(key)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setLoading(false)
    }
  }

  function logout() {
    setAdminKey('')
    setKeyInput('')
    setSnapshot(null)
    setContactSettings(null)
  }

  return (
    <div dir={language === 'ar' ? 'rtl' : 'ltr'} className="admin-page min-h-screen text-slate-800">
      <TopBar
        language={language}
        toggleLanguage={() => setLanguage((current) => current === 'ar' ? 'en' : 'ar')}
        title={t.brand}
        subtitle={t.admin}
        navHref="/"
        navLabel={t.patientPage}
      />
      <div className="admin-workspace">
        <aside className="admin-sidebar">
          <nav>
            <button className={adminPanel === 'bookings' ? 'active' : ''} type="button" onClick={() => setAdminPanel('bookings')}><span>⌂</span>{t.bookings}</button>
            <button className={adminPanel === 'waitlist' ? 'active' : ''} type="button" onClick={() => setAdminPanel('waitlist')}><span>▦</span>{t.waitlist}</button>
            <button className={adminPanel === 'analytics' ? 'active' : ''} type="button" onClick={() => setAdminPanel('analytics')}><span>♙</span>{t.analytics}</button>
            <button className={adminPanel === 'doctors' ? 'active' : ''} type="button" onClick={() => setAdminPanel('doctors')}><span>✦</span>{t.provider}</button>
          </nav>
        </aside>
      <main className="admin-main">
        <header>
          <span className="eyebrow">ADMINISTRATION</span>
          <h1 className="mt-3 text-3xl font-bold text-slate-950">{t.admin}</h1>
          <p className="mt-2 text-sm leading-7 text-slate-500">{t.adminIntro}</p>
        </header>

        {error && <div className="alert-error" role="alert">{error}</div>}

        {!adminKey ? (
          <form className="card flex flex-col gap-3 p-5 sm:max-w-xl sm:flex-row" onSubmit={enterAdmin}>
            <label className="field flex-1">
              <span>{t.adminKey}</span>
              <input
                type="password"
                autoComplete="current-password"
                value={keyInput}
                onChange={(event) => setKeyInput(event.target.value)}
              />
            </label>
            <button
              className="button button-primary self-end"
              type="submit"
              disabled={!keyInput.trim() || !institution || loading}
            >
              {loading ? t.loading : t.unlock}
            </button>
          </form>
        ) : institution && snapshot && contactSettings ? (
          <>
            <AdminDashboard
              institutionId={institution.id}
              phoneCountryCode={contactSettings.phone_country_code}
              language={language}
              t={t}
              adminKey={adminKey}
              initialSnapshot={snapshot}
              onLogout={logout}
              panel={adminPanel}
              onPanelChange={setAdminPanel}
            />
            <section className="grid gap-4 lg:grid-cols-2" aria-label={t.systemStatus}>
              <article className="card p-5">
                <h2 className="font-bold text-slate-900">{t.riskModelTitle}</h2>
                <p className="mt-2 text-sm leading-7 text-slate-600">{t.riskModelInfo}</p>
                <p className="mt-3 text-sm font-semibold text-teal-800">
                  {t.completedSamples}: {snapshot.completed_booking_samples}
                </p>
                <p className="mt-1 text-xs leading-6 text-slate-500">{t.demoDataWarning}</p>
              </article>
              <article className="card p-5">
                <h2 className="font-bold text-slate-900">{t.whatsappTitle}</h2>
                <p className="mt-2 text-sm leading-7 text-slate-600">{t.whatsappAdminInfo}</p>
              </article>
            </section>
          </>
        ) : (
          <section className="card p-8 text-center"><p>{institution ? t.adminLocked : t.loading}</p></section>
        )}
      </main>
      </div>
      <footer className="border-t border-slate-200 bg-white px-5 py-6 text-center text-xs text-slate-400">{t.safeData}</footer>
    </div>
  )
}
