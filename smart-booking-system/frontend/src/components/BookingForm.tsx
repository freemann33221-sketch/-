import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, localDateString, localDateTime } from '../lib/api'
import type {
  Branch,
  CustomerInput,
  Institution,
  Language,
  Provider,
  PublicBooking,
  Service,
  Slot,
} from '../lib/types'

interface Props {
  language: Language
  t: Record<string, string>
  institutions: Institution[]
  customer: { name: string; phone: string }
}

const TODAY = localDateString(new Date())

export function BookingForm({ language, t, institutions, customer: accountCustomer }: Props) {
  const [institutionId, setInstitutionId] = useState<number | ''>(institutions[0]?.id ?? '')
  const [branchId, setBranchId] = useState<number | ''>('')
  const [serviceId, setServiceId] = useState<number | ''>('')
  const [providerId, setProviderId] = useState<number | ''>('')
  const [branches, setBranches] = useState<Branch[]>([])
  const [services, setServices] = useState<Service[]>([])
  const [providers, setProviders] = useState<Provider[]>([])
  const [slots, setSlots] = useState<Slot[]>([])
  const [day, setDay] = useState(TODAY)
  const [selectedSlot, setSelectedSlot] = useState('')
  const [loadingSlots, setLoadingSlots] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState<PublicBooking | null>(null)
  const [waitlistJoined, setWaitlistJoined] = useState(false)
  const [offerToken, setOfferToken] = useState(
    () => new URLSearchParams(window.location.search).get('offer') ?? '',
  )
  const [whatsappConsent, setWhatsappConsent] = useState(false)

  useEffect(() => {
    if (!institutionId) return
    Promise.all([api.branches(institutionId), api.services(institutionId)])
      .then(([nextBranches, nextServices]) => {
        setBranches(nextBranches)
        setServices(nextServices)
        setBranchId(nextBranches[0]?.id ?? '')
        setServiceId(nextServices[0]?.id ?? '')
      })
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : String(cause)))
  }, [institutionId])

  useEffect(() => {
    if (!institutionId || !branchId) return
    api.providers(institutionId, branchId)
      .then((items) => {
        setProviders(items)
        setProviderId(items[0]?.id ?? '')
      })
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : String(cause)))
  }, [institutionId, branchId])

  useEffect(() => {
    let current = true
    if (!branchId || !serviceId || !providerId || !day) {
      return
    }
    api.slots(branchId, serviceId, providerId, day)
      .then((items) => {
        if (current) setSlots(items)
      })
      .catch((cause: unknown) => {
        if (current) setError(cause instanceof Error ? cause.message : String(cause))
      })
      .finally(() => {
        if (current) setLoadingSlots(false)
      })
    return () => {
      current = false
    }
  }, [branchId, serviceId, providerId, day])

  const selectedInstitution = institutions.find((item) => item.id === institutionId)
  const selectedBranch = branches.find((item) => item.id === branchId)
  const chosenSlot = useMemo(
    () => slots.find((slot) => slot.appointment_at === selectedSlot),
    [selectedSlot, slots],
  )
  const nextDays = useMemo(() => Array.from({ length: 7 }, (_, index) => {
    const date = new Date(`${TODAY}T12:00:00`)
    date.setDate(date.getDate() + index)
    const year = date.getFullYear()
    const month = String(date.getMonth() + 1).padStart(2, '0')
    const dateNumber = String(date.getDate()).padStart(2, '0')
    return {
      value: `${year}-${month}-${dateNumber}`,
      label: new Intl.DateTimeFormat(language === 'ar' ? 'ar-SY' : 'en', { weekday: 'short' })
        .format(date),
      number: new Intl.DateTimeFormat(language === 'ar' ? 'ar-SY' : 'en', { day: 'numeric' })
        .format(date),
    }
  }), [language])

  function customer(): CustomerInput {
    return {
      name: accountCustomer.name,
      phone: accountCustomer.phone,
      preferred_language: language,
      whatsapp_consent: whatsappConsent,
    }
  }

  async function submitBooking(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!institutionId || !branchId || !serviceId || !providerId || !selectedSlot) return
    setBusy(true)
    setError('')
    try {
      const result = await api.book({
        institution_id: institutionId,
        branch_id: branchId,
        service_id: serviceId,
        provider_id: providerId,
        customer: customer(),
        appointment_at: selectedSlot,
      })
      setSuccess(result)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function joinWaitlist() {
    if (!institutionId || !branchId || !serviceId) return
    setBusy(true)
    setError('')
    try {
      await api.joinWaitlist({
        institution_id: institutionId,
        branch_id: branchId,
        service_id: serviceId,
        ...(providerId ? { provider_id: providerId } : {}),
        customer: customer(),
        preferred_date: day,
      })
      setWaitlistJoined(true)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function cancelBooking() {
    if (!success) return
    setBusy(true)
    setError('')
    try {
      await api.cancelBooking(success.public_token)
      setSuccess({ ...success, status: 'cancelled' })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function acceptOffer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const result = await api.acceptWaitlistOffer(offerToken.trim())
      setSuccess(result)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setBusy(false)
    }
  }

  if (success) {
    return (
      <section className="card mx-auto max-w-2xl p-6 text-center sm:p-10">
        <span className="mx-auto grid size-14 place-items-center rounded-full bg-teal-50 text-2xl text-teal-700">✓</span>
        <h2 className="mt-4 text-2xl font-bold text-slate-900">
          {success.status === 'cancelled' ? t.cancelSuccess : t.bookingSuccess}
        </h2>
        <p className="mt-2 text-sm text-slate-500">
          {success.service_name} · {success.provider_name} · {success.branch_name}
        </p>
        <p className="mt-2 font-semibold text-slate-800">{localDateTime(success.appointment_at, language, success.timezone)}</p>
        <div className="mt-6 rounded-xl bg-slate-50 p-4 text-sm">
          <span className="text-slate-500">{t.bookingReference}: </span>
          <span className="font-mono font-semibold">{success.id}</span>
        </div>
        {success.status !== 'cancelled' && (
          <button className="button button-outline mt-5" onClick={cancelBooking} disabled={busy}>{t.cancelBooking}</button>
        )}
        {whatsappConsent && (
          <div className="mt-5 rounded-xl bg-sky-50 p-4 text-sm text-sky-900">
            <p>{t.whatsappManualInfo}</p>
          </div>
        )}
        <p className="mt-6 text-xs text-slate-400">{t.safeData}</p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <a className="button button-outline" href="/login">{t.viewMyBookings}</a>
          <button className="button button-primary" onClick={() => {
            setSuccess(null)
            setWaitlistJoined(false)
            setSelectedSlot('')
            setWhatsappConsent(false)
          }}>{t.backToBooking}</button>
        </div>
      </section>
    )
  }

  if (waitlistJoined) {
    return (
      <section className="card mx-auto max-w-xl p-8 text-center">
        <h2 className="text-2xl font-bold">{t.waitlistSuccessTitle}</h2>
        <p className="mt-3 text-slate-600">{t.waitlistSuccess}</p>
        {whatsappConsent && (
          <div className="mt-5 rounded-xl bg-sky-50 p-4 text-sm text-sky-900">
            <p>{t.whatsappManualInfo}</p>
          </div>
        )}
        <button className="button button-primary mt-6" onClick={() => setWaitlistJoined(false)}>{t.backToBooking}</button>
      </section>
    )
  }

  return (
    <div className="booking-layout mx-auto max-w-3xl space-y-4">
    <section className="booking-card overflow-hidden">
      <div className="booking-header">
        <span className="booking-avatar">م</span>
        <div>
          <h2>{t.book}</h2>
          <p>{t.bookingAs.replace('{name}', accountCustomer.name)}</p>
        </div>
      </div>
      <div className="booking-progress" aria-label="Booking steps">
        <span className="progress-line" />
        <span className="progress-step active">1</span>
        <span className="progress-step">2</span>
        <span className="progress-step">3</span>
      </div>
      <form className="booking-form" onSubmit={submitBooking}>
        {error && <div className="alert-error" role="alert">{error}</div>}
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="field">
            <span>{t.institution}</span>
            <select value={institutionId} onChange={(event) => {
              setInstitutionId(Number(event.target.value))
              setBranches([])
              setServices([])
              setProviders([])
              setSlots([])
              setSelectedSlot('')
            }} required>
              {institutions.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <label className="field">
            <span>{t.branch}</span>
            <select value={branchId} onChange={(event) => {
              setBranchId(Number(event.target.value))
              setSlots([])
              setSelectedSlot('')
              setLoadingSlots(true)
            }} required>
              {branches.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <label className="field">
            <span>{t.service}</span>
            <select value={serviceId} onChange={(event) => {
              setServiceId(Number(event.target.value))
              setSlots([])
              setSelectedSlot('')
              setLoadingSlots(true)
            }} required>
              {services.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} · {item.duration_minutes} {language === 'ar' ? 'دقيقة' : 'min'}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>{t.provider}</span>
            <select value={providerId} onChange={(event) => {
              setProviderId(Number(event.target.value))
              setSlots([])
              setSelectedSlot('')
              setLoadingSlots(true)
            }} required>
              {providers.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.specialty}</option>)}
            </select>
          </label>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="field date-field">
            <span>{t.date}</span>
            <div className="date-strip">
              {nextDays.map((date) => (
                <button
                  type="button"
                  key={date.value}
                  className={`date-chip ${day === date.value ? 'date-chip-active' : ''}`}
                  onClick={() => {
                    setDay(date.value)
                    setSlots([])
                    setSelectedSlot('')
                    setLoadingSlots(true)
                  }}
                >
                  <small>{date.label}</small>
                  <strong>{date.number}</strong>
                </button>
              ))}
            </div>
          </div>
          <div className="field">
            <span>{t.chooseTime}</span>
            {loadingSlots ? (
              <p className="mt-2 text-sm text-slate-500">{t.loading}</p>
            ) : slots.length ? (
              <div className="mt-2 flex flex-wrap gap-2">
                {slots.map((slot) => (
                  <button
                    className={`slot-chip ${selectedSlot === slot.appointment_at ? 'slot-chip-selected' : ''}`}
                    key={slot.appointment_at}
                    onClick={() => setSelectedSlot(slot.appointment_at)}
                    type="button"
                    aria-pressed={selectedSlot === slot.appointment_at}
                  >
                    {new Intl.DateTimeFormat(language === 'ar' ? 'ar-SY' : 'en', {
                      hour: 'numeric',
                      minute: '2-digit',
                      ...(selectedBranch ? { timeZone: selectedBranch.timezone } : {}),
                    }).format(new Date(slot.appointment_at))}
                  </button>
                ))}
              </div>
            ) : <p className="mt-2 text-sm text-slate-500">{t.noSlots}</p>}
          </div>
        </div>
        <label className="flex items-start gap-3 rounded-xl bg-sky-50 p-4 text-sm text-sky-900">
          <input
            className="mt-1 accent-teal-700"
            type="checkbox"
            checked={whatsappConsent}
            onChange={(event) => setWhatsappConsent(event.target.checked)}
          />
          <span>{t.whatsappConsent}</span>
        </label>
        <div className="flex flex-col gap-3 border-t border-slate-100 pt-5 sm:flex-row">
          <button className="button button-primary flex-1" type="submit" disabled={busy || !chosenSlot || !selectedInstitution}>
            {busy ? t.loading : t.submitBooking}
          </button>
          {!slots.length && (
            <button className="button button-outline flex-1" type="button" onClick={joinWaitlist} disabled={busy}>
              {t.joinWaitlist}
            </button>
          )}
        </div>
      </form>
    </section>
    <details className="card p-5" open={Boolean(offerToken)}>
      <summary className="cursor-pointer text-sm font-semibold text-slate-700">{t.haveOffer}</summary>
      <form className="mt-4 flex flex-col gap-3 sm:flex-row" onSubmit={acceptOffer}>
        <label className="field flex-1">
          <span>{t.offerToken}</span>
          <input value={offerToken} onChange={(event) => setOfferToken(event.target.value)} required minLength={32} maxLength={90} />
        </label>
        <button className="button button-primary self-end" type="submit" disabled={busy || offerToken.trim().length < 32}>
          {busy ? t.loading : t.acceptOffer}
        </button>
      </form>
    </details>
    </div>
  )
}
