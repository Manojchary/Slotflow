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
