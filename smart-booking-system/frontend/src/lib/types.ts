export type Language = 'ar' | 'en'

export interface Institution {
  id: number
  name: string
  timezone: string
  currency: string
  allow_overbooking: boolean
  max_overbook_per_slot: number
  overbooking_risk_threshold: number
}

export interface Branch {
  id: number
  institution_id: number
  name: string
  address: string
  timezone: string
  active: boolean
}

export interface Service {
  id: number
  institution_id: number
  name: string
  duration_minutes: number
  price: number
  active: boolean
}

export interface Provider {
  id: number
  institution_id: number
  branch_id: number
  name: string
  specialty: string
  active: boolean
}

export interface Slot {
  appointment_at: string
  available: boolean
  overbook_available: boolean
}

export interface PublicBooking {
  id: number
  public_token: string
  appointment_at: string
  status: string
  timezone: string
  service_name: string
  provider_name: string
  branch_name: string
}

export interface BookingDetails {
  id: number
  institution_id: number
  branch_id: number
  service_id: number
  service_name: string
  provider_id: number
  provider_name: string
  customer_id: number
  customer_name: string
  phone: string
  appointment_at: string
  branch_timezone: string
  status: 'confirmed' | 'attended' | 'no_show' | 'cancelled'
  whatsapp_consent: boolean
  risk_score: number
  risk_model: string
  overbooked: boolean
}

export interface CustomerAccountAuth {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  username: string
  name: string
  phone: string | null
}

export interface CustomerAccountBooking {
  id: number
  appointment_at: string
  status: 'confirmed' | 'attended' | 'no_show' | 'cancelled'
  timezone: string
  service_name: string
  provider_name: string
  branch_name: string
}

export interface CustomerAccountDashboard {
  username: string
  name: string
  phone: string | null
  bookings: CustomerAccountBooking[]
}

export interface WaitlistEntry {
  id: number
  institution_id: number
  branch_id: number
  service_id: number
  provider_id: number | null
  customer_id: number
  service_name: string
  customer_name: string
  phone: string
  whatsapp_consent: boolean
  preferred_date: string
  status: string
  offer_token: string | null
  branch_timezone: string
  offered_appointment_at: string | null
  offer_expires_at: string | null
  created_at: string
}

export interface Analytics {
  from_date: string
  to_date: string
  total_bookings: number
  attended: number
  no_shows: number
  cancellations: number
  no_show_rate: number
  revenue: number
  daily: Array<{
    day: string
    bookings: number
    attended: number
    no_shows: number
    cancellations: number
    confirmed: number
    revenue: number
  }>
}

export interface AdminSnapshot {
  bookings: BookingDetails[]
  completed_booking_samples: number
  waitlist: WaitlistEntry[]
  analytics: Analytics
}

export interface WhatsAppContactSettings {
  phone_country_code: string
}

export interface CustomerInput {
  name: string
  phone: string
  preferred_language: Language
  whatsapp_consent: boolean
}
