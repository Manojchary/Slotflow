import type { Booking } from '../api/types'
import { formatPeriod, formatPrice } from '../format'

export const STATUS_NAMES: Record<Booking['status'], string> = {
  held: 'Waiting for payment',
  confirmed: 'Confirmed',
  expired: 'Expired',
  cancelled: 'Cancelled',
}

export function BookingSummary({ booking }: { booking: Booking }) {
  return (
    <dl>
      <dt>Place</dt>
      <dd>
        {booking.resource_name}, {booking.venue_name}
      </dd>
      <dt>Time ({booking.timezone})</dt>
      <dd>{formatPeriod(booking.starts_at, booking.ends_at, booking.timezone)}</dd>
      <dt>Price</dt>
      <dd>{formatPrice(booking.amount_paise)}</dd>
    </dl>
  )
}
