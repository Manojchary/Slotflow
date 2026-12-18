export type Status = 'active' | 'inactive'

export interface User {
  id: string
  email: string
  role: 'customer' | 'owner' | 'admin'
}

export interface Page<Item> {
  items: Item[]
  total: number
}

export interface Venue {
  id: string
  name: string
  address: string
  timezone: string
}

export interface Resource {
  id: string
  name: string
  duration_minutes: number
  capacity: number
  price_paise: number
}

export interface VenueWithResources {
  venue: Venue
  resources: Resource[]
}

export interface ResourceWithVenue extends Resource {
  venue: Venue
}

export interface Slot {
  id: string
  starts_at: string
  ends_at: string
}

export interface Availability {
  timezone: string
  date_from: string
  date_to: string
  slots: Slot[]
}

export interface OwnerVenue extends Venue {
  status: Status
}

export interface OwnerResource extends Resource {
  status: Status
}

export interface OwnerVenueWithResources {
  venue: OwnerVenue
  resources: OwnerResource[]
}

/** Times are wall-clock times at the venue. Weekday 0 is Monday. */
export interface OpeningPeriod {
  weekday: number
  opens_at: string
  closes_at: string
}

export interface OwnerResourceDetail extends OwnerResource {
  venue: OwnerVenue
  opening_hours: OpeningPeriod[]
}

export interface Booking {
  id: string
  status: 'held' | 'confirmed' | 'expired' | 'cancelled'
  amount_paise: number
  /** When a hold ends. It has no meaning for other statuses. */
  expires_at: string
  created_at: string
  slot_id: string
  starts_at: string
  ends_at: string
  resource_id: string
  resource_name: string
  venue_id: string
  venue_name: string
  timezone: string
}

export interface VenueBooking extends Booking {
  customer_email: string
}

/** Public options for Razorpay Checkout. */
export interface Checkout {
  key_id: string
  order_id: string
  amount_paise: number
  currency: string
  expires_at: string
}

export interface Payment {
  status: 'creating' | 'open' | 'failed' | 'paid' | 'needs_review'
  amount_paise: number
}

export interface AdminUser extends User {
  is_active: boolean
  created_at: string
}

export interface AdminVenue extends OwnerVenue {
  owner_email: string
}

export interface PaymentToReview {
  id: string
  received_at: string
  outcome:
    | 'late_payment'
    | 'amount_mismatch'
    | 'booking_mismatch'
    | 'extra_payment'
    | 'unknown_order'
  provider_payment_id: string | null
  provider_order_id: string | null
  amount_paise: number | null
  currency: string | null
  booking_id: string | null
  customer_email: string | null
}
