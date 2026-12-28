import { useEffect, useState } from 'react'
import { BookingForm } from '../components/BookingForm'
import { TopBar } from '../components/TopBar'
import { api, ApiError } from '../lib/api'
import { copy } from '../lib/i18n'
import type { CustomerAccountDashboard, Institution, Language } from '../lib/types'

type AccountAccess = 'checking' | 'required' | 'ready' | 'profileIncomplete' | 'error'

export function PatientPage() {
  const [language, setLanguage] = useState<Language>('ar')
  const [accountAccess, setAccountAccess] = useState<AccountAccess>(
    () => sessionStorage.getItem('mawid-account-token') ? 'checking' : 'required',
  )
  const [account, setAccount] = useState<CustomerAccountDashboard | null>(null)
  const [institutions, setInstitutions] = useState<Institution[]>([])
  const [error, setError] = useState('')
  const [accountError, setAccountError] = useState('')
  const t = copy[language]

  useEffect(() => {
    api.institutions()
      .then(setInstitutions)
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : String(cause)))
  }, [])

  useEffect(() => {
    const token = sessionStorage.getItem('mawid-account-token')
    if (!token) return
    let active = true
    api.accountBookings(token)
      .then((result) => {
        if (!active) return
        setAccount(result)
        setAccountAccess(result.phone ? 'ready' : 'profileIncomplete')
      })
      .catch((cause: unknown) => {
        if (!active) return
        if (cause instanceof ApiError && cause.status === 401) {
          sessionStorage.removeItem('mawid-account-token')
          setAccountAccess('required')
          return
        }
        setAccountError(cause instanceof Error ? cause.message : String(cause))
        setAccountAccess('error')
      })
    return () => {
      active = false
    }
  }, [])

  return (
    <div dir={language === 'ar' ? 'rtl' : 'ltr'} className="patient-page min-h-screen text-slate-800">
      <TopBar
        language={language}
        toggleLanguage={() => setLanguage((current) => current === 'ar' ? 'en' : 'ar')}
        title={t.brand}
        subtitle={t.tagline}
        navHref="/admin"
        navLabel={t.admin}
        accountHref="/login"
        accountLabel={t.customerLogin}
      />
      <main className="patient-main">
        {error && <div className="alert-error mb-5" role="alert">{error}</div>}
        {accountError && <div className="alert-error mb-5" role="alert">{accountError}</div>}
        {accountAccess === 'checking' ? (
          <section className="card p-8 text-center"><p>{t.loading}</p></section>
        ) : accountAccess === 'required' ? (
          <section className="card mx-auto max-w-2xl p-8 text-center">
            <h2 className="text-xl font-bold text-slate-900">{t.loginRequiredTitle}</h2>
            <p className="mt-3 text-sm leading-7 text-slate-500">{t.loginRequired}</p>
            <a href="/login?next=/" className="button button-primary mt-5">{t.loginToBook}</a>
          </section>
        ) : accountAccess === 'profileIncomplete' ? (
          <section className="card mx-auto max-w-2xl p-8 text-center">
            <h2 className="text-xl font-bold text-slate-900">{t.accountPhoneMissing}</h2>
            <a href="/login" className="button button-primary mt-5">{t.accountTitle}</a>
          </section>
        ) : accountAccess === 'error' ? (
          <section className="card p-8 text-center"><p>{t.errorTitle}</p></section>
        ) : account?.phone && institutions.length ? (
          <BookingForm
            language={language}
            t={t}
            institutions={institutions}
            customer={{ name: account.name, phone: account.phone }}
          />
        ) : !error ? (
          <section className="card p-8 text-center"><p>{t.loading}</p></section>
        ) : null}
      </main>
      <footer className="border-t border-slate-200 bg-white px-5 py-6 text-center text-xs text-slate-400">{t.safeData}</footer>
    </div>
  )
}
