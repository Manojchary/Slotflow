import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'

import { api } from '../api/client'
import type { Page, VenueBooking } from '../api/types'
import { STATUS_NAMES } from '../bookings/BookingSummary'
import { DataTable } from '../components/DataTable'
import { Pager, QueryState, usePageQuery } from '../components/QueryState'
import { ViewLinks } from '../components/ViewLinks'
import { formatPeriod, formatPrice } from '../format'

export function VenueBookings({ venueId }: { venueId: string }) {
  const [params] = useSearchParams()
  const past = params.get('bookings') === 'past'
  const { page, query } = usePageQuery()
  const bookings = useQuery({
    queryKey: ['owner', 'bookings', venueId, past, page],
    queryFn: () =>
      api.get<Page<VenueBooking>>(`/owner/venues/${venueId}/bookings?${query}&past=${past}`),
    placeholderData: keepPreviousData,
  })
  return (
    <section>
      <h2>Bookings</h2>
      <ViewLinks
        label="Bookings to show"
        links={[
          { name: 'Upcoming', to: '?', current: !past },
          { name: 'Past', to: '?bookings=past', current: past },
        ]}
      />
      <QueryState query={bookings}>
        {({ items, total }) => (
          <>
            {items.length === 0 ? (
              <p>{past ? 'There are no past bookings.' : 'There are no upcoming bookings.'}</p>
            ) : (
              <DataTable
                label="Bookings"
                columns={['Time', 'Place', 'Customer', 'Price', 'Status']}
                rows={items.map((booking) => ({
                  key: booking.id,
                  cells: [
                    formatPeriod(booking.starts_at, booking.ends_at, booking.timezone),
                    booking.resource_name,
                    booking.customer_email,
                    formatPrice(booking.amount_paise),
                    STATUS_NAMES[booking.status],
                  ],
                }))}
              />
            )}
            <Pager page={page} total={total} />
          </>
        )}
      </QueryState>
    </section>
  )
}
