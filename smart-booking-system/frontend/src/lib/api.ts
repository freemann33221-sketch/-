import type {
  Analytics,
  AdminSnapshot,
  BookingDetails,
  Branch,
  CustomerAccountAuth,
  CustomerAccountDashboard,
  CustomerInput,
  Institution,
  WhatsAppContactSettings,
  Provider,
  PublicBooking,
  Service,
  Slot,
  WaitlistEntry,
} from './types'

const API_BASE = (import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:9000/api').replace(/\/$/, '')

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  adminKey?: string,
  accountToken?: string,
): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body) headers.set('Content-Type', 'application/json')
  if (adminKey) headers.set('X-Admin-Key', adminKey)
  if (accountToken) headers.set('Authorization', `Bearer ${accountToken}`)

  const response = await fetch(`${API_BASE}${path}`, { ...options, headers })
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const body = (await response.json()) as { detail?: string }
      if (body.detail) message = body.detail
    } catch {
      message = `Request failed (${response.status})`
    }
    throw new ApiError(message, response.status)
  }
  return response.json() as Promise<T>
}

export const api = {
  institutions: () => request<Institution[]>('/institutions'),
  branches: (institutionId: number) =>
    request<Branch[]>(`/institutions/${institutionId}/branches`),
  services: (institutionId: number) =>
    request<Service[]>(`/institutions/${institutionId}/services`),
  providers: (institutionId: number, branchId?: number) =>
    request<Provider[]>(
      `/institutions/${institutionId}/providers${branchId ? `?branch_id=${branchId}` : ''}`,
    ),
  createProvider: (
    institutionId: number,
    data: { branch_id: number; name: string; specialty: string; service_ids: number[] },
    key: string,
  ) =>
    request<Provider>(
      `/institutions/${institutionId}/providers`,
      { method: 'POST', body: JSON.stringify(data) },
      key,
    ),
  slots: (branchId: number, serviceId: number, providerId: number, day: string) =>
    request<Slot[]>(
      `/bookings/slots?branch_id=${branchId}&service_id=${serviceId}&provider_id=${providerId}&day=${day}`,
    ),
  book: (data: {
    institution_id: number
    branch_id: number
    service_id: number
    provider_id: number
    customer: CustomerInput
    appointment_at: string
  }) =>
    request<PublicBooking>('/bookings', {
      method: 'POST',
      body: JSON.stringify(data),
    }, undefined, sessionStorage.getItem('mawid-account-token') ?? undefined),
  registerAccount: (data: { username: string; name: string; phone: string; password: string }) =>
    request<CustomerAccountAuth>('/accounts/register', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  loginAccount: (data: { username: string; password: string }) =>
    request<CustomerAccountAuth>('/accounts/login', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  updateAccountPhone: (phone: string, accountToken: string) =>
    request<CustomerAccountDashboard>(
      '/accounts/me/phone',
      { method: 'PUT', body: JSON.stringify({ phone }) },
      undefined,
      accountToken,
    ),
  accountBookings: (accountToken: string) =>
    request<CustomerAccountDashboard>('/accounts/me/bookings', {}, undefined, accountToken),
  joinWaitlist: (data: {
    institution_id: number
    branch_id: number
    service_id: number
    provider_id?: number
    customer: CustomerInput
    preferred_date: string
  }) =>
    request<WaitlistEntry>('/waitlist', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  acceptWaitlistOffer: (token: string) =>
    request<PublicBooking>(`/waitlist/offers/${encodeURIComponent(token)}/accept`, {
      method: 'POST',
    }, undefined, sessionStorage.getItem('mawid-account-token') ?? undefined),
  cancelBooking: (token: string) =>
    request<{ status: string; waitlist_offer_created: boolean }>(
      `/bookings/public/${encodeURIComponent(token)}/cancel`,
      { method: 'POST' },
    ),
  dashboard: async (institutionId: number, key: string): Promise<AdminSnapshot> => {
    const today = new Date()
    const from = new Date(today)
    from.setDate(from.getDate() - 29)
    const [bookings, history, waitlist, analytics] = await Promise.all([
      request<BookingDetails[]>(
        `/bookings?institution_id=${institutionId}&upcoming_only=true&limit=10`,
        {},
        key,
      ),
      request<BookingDetails[]>(`/bookings?institution_id=${institutionId}`, {}, key),
      request<WaitlistEntry[]>(`/waitlist?institution_id=${institutionId}`, {}, key),
      request<Analytics>(
        `/analytics/summary?institution_id=${institutionId}&from_date=${localDateString(from)}&to_date=${localDateString(today)}`,
        {},
        key,
      ),
    ])
    return {
      bookings,
      completed_booking_samples: history.filter((booking) =>
        (booking.status === 'attended' || booking.status === 'no_show')
        && !booking.risk_model.startsWith('MOCK DEMONSTRATION DATA')
      ).length,
      waitlist,
      analytics,
    }
  },
  contactSettings: (key: string) =>
    request<WhatsAppContactSettings>(
      '/notifications/contact-settings',
      {},
      key,
    ),
  updateBookingStatus: (
    bookingId: number,
    status: BookingDetails['status'],
    key: string,
  ) =>
    request<BookingDetails>(
      `/bookings/${bookingId}/status`,
      { method: 'PATCH', body: JSON.stringify({ status }) },
      key,
    ),
}

export function whatsappChatUrl(
  phone: string,
  countryCode: string,
  message: string,
): string | null {
  const digits = phone.replace(/\D/g, '')
  let internationalDigits: string
  if (phone.trim().startsWith('+')) {
    internationalDigits = digits
  } else if (digits.startsWith('00')) {
    internationalDigits = digits.slice(2)
  } else if (digits.startsWith(countryCode)) {
    internationalDigits = digits
  } else if (digits.startsWith('0')) {
    internationalDigits = `${countryCode}${digits.slice(1)}`
  } else {
    internationalDigits = `${countryCode}${digits}`
  }
  if (!/^\d{6,15}$/.test(internationalDigits)) return null
  return `https://wa.me/${internationalDigits}?text=${encodeURIComponent(message)}`
}

export function localDateString(date: Date): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export function localDateTime(value: string, language: 'ar' | 'en', timeZone?: string): string {
  return new Intl.DateTimeFormat(language === 'ar' ? 'ar-SY' : 'en', {
    dateStyle: 'medium',
    timeStyle: 'short',
    ...(timeZone ? { timeZone } : {}),
  }).format(new Date(value))
}
