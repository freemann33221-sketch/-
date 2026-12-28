import { useEffect, useState, type FormEvent } from 'react'
import { api, localDateTime, whatsappChatUrl } from '../lib/api'
import type { AdminSnapshot, BookingDetails, Branch, Language, Provider, Service } from '../lib/types'

export type AdminPanel = 'bookings' | 'waitlist' | 'analytics' | 'doctors'
interface Props {
  institutionId: number
  phoneCountryCode: string
  language: Language
  t: Record<string, string>
  adminKey: string
  initialSnapshot: AdminSnapshot
  onLogout: () => void
  panel: AdminPanel
  onPanelChange: (panel: AdminPanel) => void
}

export function AdminDashboard({
  institutionId,
  phoneCountryCode,
  language,
  t,
  adminKey,
  initialSnapshot,
  onLogout,
  panel,
  onPanelChange,
}: Props) {
  const [snapshot, setSnapshot] = useState(initialSnapshot)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)
  const [branches, setBranches] = useState<Branch[]>([])
  const [services, setServices] = useState<Service[]>([])
  const [providers, setProviders] = useState<Provider[]>([])
  const [branchId, setBranchId] = useState<number | ''>('')
  const [providerName, setProviderName] = useState('')
  const [specialty, setSpecialty] = useState('')
  const [serviceIds, setServiceIds] = useState<number[]>([])
  const [providersLoading, setProvidersLoading] = useState(true)
  const [creatingProvider, setCreatingProvider] = useState(false)

  useEffect(() => {
    let active = true
    Promise.all([
      api.branches(institutionId),
      api.services(institutionId),
      api.providers(institutionId),
    ])
      .then(([nextBranches, nextServices, nextProviders]) => {
        if (!active) return
        setBranches(nextBranches)
        setServices(nextServices)
        setProviders(nextProviders)
        setBranchId((current) => current || nextBranches[0]?.id || '')
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : String(cause))
      })
      .finally(() => {
        if (active) setProvidersLoading(false)
      })
    return () => {
      active = false
    }
  }, [institutionId])

  async function loadProviders() {
    setProvidersLoading(true)
    setError('')
    setMessage('')
    try {
      const [nextBranches, nextServices, nextProviders] = await Promise.all([
        api.branches(institutionId),
        api.services(institutionId),
        api.providers(institutionId),
      ])
      setBranches(nextBranches)
      setServices(nextServices)
      setProviders(nextProviders)
      setBranchId((current) => current || nextBranches[0]?.id || '')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setProvidersLoading(false)
    }
  }

  async function load() {
    setLoading(true)
    setError('')
    try {
      setSnapshot(await api.dashboard(institutionId, adminKey))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setLoading(false)
    }
  }

  async function updateStatus(bookingId: number, status: BookingDetails['status']) {
    setError('')
    setMessage('')
    try {
      await api.updateBookingStatus(bookingId, status, adminKey)
      setMessage(t.registered)
      await load()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    }
  }

  async function createProvider(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!branchId || !serviceIds.length) return
    setError('')
    setMessage('')
    setCreatingProvider(true)
    try {
      const provider = await api.createProvider(institutionId, {
        branch_id: branchId,
        name: providerName.trim(),
        specialty: specialty.trim(),
        service_ids: serviceIds,
      }, adminKey)
      setProviders((current) => [...current, provider].sort((a, b) => a.name.localeCompare(b.name)))
      setProviderName('')
      setSpecialty('')
      setServiceIds([])
      setMessage(t.doctorCreated)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setCreatingProvider(false)
    }
  }

  const nav: Array<{ id: AdminPanel; label: string }> = [
    { id: 'bookings', label: t.bookings },
    { id: 'waitlist', label: t.waitlist },
    { id: 'analytics', label: t.analytics },
    { id: 'doctors', label: t.doctorManagement },
  ]
  const confirmedUpcoming = snapshot.bookings.filter((booking) => booking.status === 'confirmed')
  const expectedNoShows = confirmedUpcoming.reduce((total, booking) => total + booking.risk_score, 0)
  const expectedAttendances = confirmedUpcoming.length - expectedNoShows
  const formatExpected = (value: number) => new Intl.NumberFormat(
    language === 'ar' ? 'ar-SY' : 'en',
    { maximumFractionDigits: 1 },
  ).format(value)

  function bookingWhatsAppUrl(item: BookingDetails): string | null {
    if (!item.whatsapp_consent || item.status !== 'confirmed') return null
    const appointment = localDateTime(item.appointment_at, language, item.branch_timezone)
    const text = language === 'ar'
      ? `مرحباً ${item.customer_name}، هذا تذكير بموعدك رقم ${item.id} بتاريخ ${appointment}. يرجى الرد إذا رغبت بتعديل الموعد.`
      : `Hello ${item.customer_name}, this is a reminder for appointment ${item.id} on ${appointment}. Reply if you need to change it.`
    return whatsappChatUrl(item.phone, phoneCountryCode, text)
  }

  function waitlistWhatsAppUrl(item: AdminSnapshot['waitlist'][number]): string | null {
    if (!item.whatsapp_consent) return null
    const offeredAt = item.offered_appointment_at
      ? localDateTime(item.offered_appointment_at, language, item.branch_timezone)
      : null
    const offerUrl = item.offer_token
      ? `${window.location.origin}/?offer=${encodeURIComponent(item.offer_token)}`
      : null
    const text = language === 'ar'
      ? offeredAt && offerUrl
        ? `مرحباً ${item.customer_name}، توفر لك موعد بتاريخ ${offeredAt}. لقبول العرض وإتمام الحجز، افتح الرابط: ${offerUrl}`
        : `مرحباً ${item.customer_name}، بخصوص طلبك في قائمة الانتظار بتاريخ ${item.preferred_date}، يرجى الرد إذا رغبت بمتابعة الطلب.`
      : offeredAt && offerUrl
        ? `Hello ${item.customer_name}, a slot is available on ${offeredAt}. Open this link to accept and book: ${offerUrl}`
        : `Hello ${item.customer_name}, regarding your waitlist request for ${item.preferred_date}, reply if you would like to continue.`
    return whatsappChatUrl(item.phone, phoneCountryCode, text)
  }

  return (
    <div className="space-y-6">
      {error && <div className="alert-error" role="alert">{error}</div>}
      {message && <div className="alert-success" role="status">{message}</div>}
      {panel === 'doctors' && (
      <section className="card p-5 sm:p-7">
        <div className="mb-5 flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
          <div>
            <h2 className="text-xl font-bold text-slate-900">{t.doctorManagement}</h2>
            <p className="mt-1 text-sm text-slate-500">{t.doctorManagementIntro}</p>
          </div>
          <button className="button button-outline" onClick={() => void loadProviders()} disabled={providersLoading}>
            {providersLoading ? t.loading : t.refreshDoctors}
          </button>
        </div>
        {providersLoading ? (
          <p className="py-8 text-center text-sm text-slate-500">{t.loading}</p>
        ) : (
          <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
            <form className="space-y-4 rounded-2xl border border-slate-100 p-5" onSubmit={createProvider}>
              <h3 className="font-bold text-slate-900">{t.addDoctor}</h3>
              <label className="field">
                <span>{t.branch}</span>
                <select
                  value={branchId}
                  onChange={(event) => setBranchId(event.target.value ? Number(event.target.value) : '')}
                  required
                >
                  <option value="">{t.selectBranch}</option>
                  {branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}
                </select>
              </label>
              <label className="field">
                <span>{t.doctorName}</span>
                <input value={providerName} onChange={(event) => setProviderName(event.target.value)} required minLength={2} maxLength={120} />
              </label>
              <label className="field">
                <span>{t.specialty}</span>
                <input
                  list="doctor-specialties"
                  value={specialty}
                  onChange={(event) => setSpecialty(event.target.value)}
                  required
                  minLength={2}
                  maxLength={120}
                />
                <datalist id="doctor-specialties">
                  {(language === 'ar'
                    ? ['قلبية', 'أذنية وأنف وحنجرة', 'طب عام', 'أطفال', 'جلدية', 'عظمية']
                    : ['Cardiology', 'Ear, nose and throat', 'General medicine', 'Pediatrics', 'Dermatology', 'Orthopedics']
                  ).map((item) => <option key={item} value={item} />)}
                </datalist>
              </label>
              <fieldset className="space-y-2">
                <legend className="mb-2 text-sm font-medium text-slate-700">{t.doctorServices}</legend>
                {services.length ? services.map((service) => (
                    <label className="flex items-center gap-2 text-sm text-slate-600" key={service.id}>
                      <input
                        className="accent-teal-700"
                        type="checkbox"
                        checked={serviceIds.includes(service.id)}
                        onChange={(event) => setServiceIds((current) => event.target.checked
                          ? [...current, service.id]
                          : current.filter((id) => id !== service.id))}
                      />
                      <span>{service.name}</span>
                    </label>
                  )) : <p className="text-sm text-slate-500">{t.noServicesForDoctors}</p>}
              </fieldset>
              {!branches.length && <p className="text-sm text-rose-700">{t.noBranchesForDoctors}</p>}
              <button
                className="button button-primary w-full"
                type="submit"
                disabled={creatingProvider || !branchId || !providerName.trim() || !specialty.trim() || !serviceIds.length}
              >
                {creatingProvider ? t.loading : t.addDoctor}
              </button>
            </form>
            <section>
              <h3 className="mb-3 font-bold text-slate-900">{t.doctorManagement}</h3>
              {providers.length ? (
                <ul className="divide-y divide-slate-100 rounded-2xl border border-slate-100">
                  {providers.map((provider) => (
                    <li className="flex flex-col gap-1 px-4 py-3 sm:flex-row sm:items-center sm:justify-between" key={provider.id}>
                      <span className="font-semibold text-slate-800">{provider.name}</span>
                      <span className="text-sm text-slate-500">
                        {provider.specialty} · {branches.find((branch) => branch.id === provider.branch_id)?.name ?? ''}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : <p className="empty-state">{t.emptyDoctors}</p>}
            </section>
          </div>
        )}
      </section>
      )}

      {panel !== 'doctors' && (
      <section className="card overflow-hidden">
      <div className="flex flex-col justify-between gap-4 border-b border-slate-100 px-5 py-5 sm:flex-row sm:items-center sm:px-7">
        <div><span className="eyebrow">{t.admin}</span><h2 className="mt-1 text-xl font-bold">{t.admin}</h2></div>
        <div className="flex flex-wrap gap-2">
          <button className="button button-quiet" onClick={onLogout}>{t.logout}</button>
          <button className="button button-quiet" onClick={() => void load()} disabled={loading}>{loading ? t.loading : t.reload}</button>
        </div>
      </div>
      <nav className="flex gap-2 overflow-x-auto border-b border-slate-100 px-5 py-3 sm:px-7">
        {nav.map((item) => (
          <button className={`tab-button ${panel === item.id ? 'tab-button-active' : ''}`} key={item.id} onClick={() => onPanelChange(item.id)} type="button">{item.label}</button>
        ))}
      </nav>
      <div className="space-y-4 p-5 sm:p-7">
        {panel === 'bookings' && (
          <div className="overflow-x-auto">
            {snapshot.bookings.length ? (
              <div className="space-y-4">
                {confirmedUpcoming.length > 0 && (
                  <>
                    <div className="grid gap-4 sm:grid-cols-2">
                      <article className="metric-card">
                        <span>{t.predictedAttendance}</span>
                        <strong>{formatExpected(expectedAttendances)} / {confirmedUpcoming.length}</strong>
                      </article>
                      <article className="metric-card">
                        <span>{t.predictedNoShows}</span>
                        <strong>{formatExpected(expectedNoShows)} / {confirmedUpcoming.length}</strong>
                      </article>
                    </div>
                    <p className="text-xs leading-6 text-slate-500">
                      {t.forecastDisclaimer} {confirmedUpcoming[0].risk_model}
                    </p>
                  </>
                )}
                <table className="data-table">
                  <thead><tr><th>{t.customer}</th><th>{t.appointment}</th><th>{t.status}</th><th>{t.risk}</th><th>{t.actions}</th></tr></thead>
                  <tbody>{snapshot.bookings.map((item) => (
                    <tr key={item.id}>
                      <td><span className="font-semibold">{item.customer_name}</span><small>{item.phone}</small></td>
                      <td>{localDateTime(item.appointment_at, language, item.branch_timezone)}<small>{item.service_name} · {item.provider_name}</small></td>
                      <td><span className={`status-pill status-${item.status}`}>{t[item.status]}</span></td>
                      <td>{item.status === 'confirmed' ? `${Math.round(item.risk_score * 100)}%` : '—'}</td>
                      <td><div className="flex gap-2">
                        {item.status === 'confirmed' && <>
                          {bookingWhatsAppUrl(item) && (
                            <a className="table-action" href={bookingWhatsAppUrl(item) ?? undefined} target="_blank" rel="noreferrer">
                              {t.openWhatsApp}
                            </a>
                          )}
                          <button className="table-action" onClick={() => void updateStatus(item.id, 'attended')}>{t.markAttended}</button>
                          <button className="table-action" onClick={() => void updateStatus(item.id, 'no_show')}>{t.markNoShow}</button>
                          <button className="table-action table-action-danger" onClick={() => void updateStatus(item.id, 'cancelled')}>{t.cancel}</button>
                        </>}
                      </div></td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <p className="empty-state">{t.emptyUpcomingBookings}</p>}
          </div>
        )}
        {panel === 'waitlist' && (
          <div className="overflow-x-auto">
            {snapshot.waitlist.length ? (
              <table className="data-table">
                <thead><tr><th>{t.customer}</th><th>{t.date}</th><th>{t.status}</th><th>{t.registered}</th><th>{t.actions}</th></tr></thead>
                <tbody>{snapshot.waitlist.map((item) => (
                  <tr key={item.id}>
                    <td><span className="font-semibold">{item.customer_name}</span><small>{item.phone} · {item.service_name}</small></td>
                    <td>{item.preferred_date}</td>
                    <td><span className="status-pill status-waiting">{t[item.status] ?? item.status}</span></td>
                    <td>{localDateTime(item.created_at, language)}</td>
                    <td>
                      {waitlistWhatsAppUrl(item) ? (
                        <a className="table-action" href={waitlistWhatsAppUrl(item) ?? undefined} target="_blank" rel="noreferrer">
                          {t.openWhatsApp}
                        </a>
                      ) : item.whatsapp_consent ? (
                        <span className="text-xs text-slate-500">{t.invalidWhatsAppPhone}</span>
                      ) : (
                        <span className="text-xs text-slate-500">{t.whatsappConsentRequired}</span>
                      )}
                    </td>
                  </tr>
                ))}</tbody>
              </table>
            ) : <p className="empty-state">{t.emptyWaitlist}</p>}
          </div>
        )}
        {panel === 'analytics' && (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            {[
              [t.totalBookings, snapshot.analytics.total_bookings],
              [t.attendance, snapshot.analytics.attended],
              [t.noShows, snapshot.analytics.no_shows],
              [t.noShowRate, `${(snapshot.analytics.no_show_rate * 100).toFixed(1)}%`],
              [t.revenue, new Intl.NumberFormat(language === 'ar' ? 'ar-SY' : 'en', { maximumFractionDigits: 0 }).format(snapshot.analytics.revenue)],
            ].map(([label, value]) => (
              <article className="metric-card" key={String(label)}><span>{label}</span><strong>{value}</strong></article>
            ))}
          </div>
        )}
      </div>
      </section>
      )}
    </div>
  )
}
