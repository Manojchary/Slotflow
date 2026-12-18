import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { api } from '../api/client'
import type { Booking, Page } from '../api/types'
import { Pager, QueryState, usePageQuery } from '../components/QueryState'
import { BookingSummary, STATUS_NAMES } from './BookingSummary'

export function MyBookingsPage() {
  const { page, query } = usePageQuery()
  const bookings = useQuery({
    queryKey: ['bookings', page],
    queryFn: () => api.get<Page<Booking>>(`/bookings/me?${query}`),
    placeholderData: keepPreviousData,
    // A hold can end or be confirmed while the page is open.
    refetchInterval: ({ state }) =>
      state.data?.items.some((booking) => booking.status === 'held') ? 15_000 : false,
  })
  return (
    <>
      <title>My bookings · SlotFlow</title>
      <h1>My bookings</h1>
      <QueryState query={bookings}>
        {({ items, total }) => (
          <>
            {items.length === 0 ? (
              <p>
                You have no bookings yet. <Link to="/">Find a venue</Link>
              </p>
            ) : (
              <ul className="cards">
                {items.map((booking) => (
                  <li key={booking.id} className="card">
                    <h2>{STATUS_NAMES[booking.status]}</h2>
                    <BookingSummary booking={booking} />
                    <Actions booking={booking} />
                  </li>
                ))}
              </ul>
            )}
            <Pager page={page} total={total} />
          </>
        )}
      </QueryState>
    </>
  )
}

function Actions({ booking }: { booking: Booking }) {
  const [openedAt] = useState(() => Date.now())
  if (booking.status === 'held') {
    return (
      <p>
        <Link to={`/checkout/${booking.id}`}>Continue to payment</Link>
      </p>
    )
  }
  // The server decides whether it is too late. This only hides a button that cannot work.
  if (booking.status === 'confirmed' && Date.parse(booking.starts_at) > openedAt) {
    return <CancelBooking booking={booking} />
  }
  return null
}

function CancelBooking({ booking }: { booking: Booking }) {
  const queryClient = useQueryClient()
  const [step, setStep] = useState<'start' | 'asking' | 'kept'>('start')
  const cancel = useMutation({
    mutationFn: () => api.post<Booking>(`/bookings/${booking.id}/cancel`),
    onSettled: () => {
      for (const name of ['bookings', 'booking', 'availability']) {
        void queryClient.invalidateQueries({ queryKey: [name] })
      }
    },
  })

  if (step !== 'asking') {
    return (
      <button
        type="button"
        className="secondary"
        // Keyboard users continue where they were after "Keep booking".
        autoFocus={step === 'kept'}
        onClick={() => setStep('asking')}
      >
        Cancel booking
      </button>
    )
  }
  return (
    <div role="group" aria-label="Cancel this booking?">
      <p>Cancel this booking? The payment is not refunded automatically.</p>
      <div className="submit">
        <button
          type="button"
          className="secondary"
          autoFocus
          disabled={cancel.isPending}
          onClick={() => {
            cancel.reset()
            setStep('kept')
          }}
        >
          Keep booking
        </button>
        <button
          type="button"
          className="danger"
          disabled={cancel.isPending}
          onClick={() => cancel.mutate()}
        >
          {cancel.isPending ? 'Please wait…' : 'Yes, cancel it'}
        </button>
        {cancel.error && <p role="alert">{cancel.error.message}</p>}
      </div>
    </div>
  )
}
