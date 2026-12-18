import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'

import { api, ApiError } from '../api/client'
import type { Booking, Checkout, Payment } from '../api/types'
import { useSession } from '../auth/session'
import { QueryState } from '../components/QueryState'
import { formatPrice, formatRemaining, formatTime } from '../format'
import { BookingSummary } from './BookingSummary'
import { openCheckout } from './razorpay'

const REFRESH_MS = 3_000

export function CheckoutPage() {
  const { bookingId = '' } = useParams()
  const path = `/bookings/${encodeURIComponent(bookingId)}`
  const queryClient = useQueryClient()
  // The server decides every state shown here. The browser only asks again.
  const booking = useQuery({
    queryKey: ['booking', bookingId],
    queryFn: () => api.get<Booking>(path),
    refetchInterval: ({ state }) => (state.data?.status === 'held' ? REFRESH_MS : false),
  })
  const payment = useQuery({
    queryKey: ['payment', bookingId],
    queryFn: async () => {
      try {
        return await api.get<Payment>(`${path}/payment`)
      } catch (error) {
        if (error instanceof ApiError && error.code === 'payment_not_found') {
          return null
        }
        throw error
      }
    },
    refetchInterval: ({ state }) => (state.data?.status === 'open' ? REFRESH_MS : false),
  })

  const status = booking.data?.status
  useEffect(() => {
    if (status && status !== 'held') {
      void queryClient.invalidateQueries({ queryKey: ['availability'] })
      void queryClient.invalidateQueries({ queryKey: ['bookings'] })
    }
  }, [queryClient, status])

  return (
    <>
      <title>Checkout · SlotFlow</title>
      <QueryState query={booking}>
        {(data) => (
          <>
            <h1>{HEADINGS[data.status]}</h1>
            <div className="card narrow">
              <BookingSummary booking={data} />
            </div>
            <Outcome booking={data} payment={payment.data ?? null} />
          </>
        )}
      </QueryState>
    </>
  )
}

const HEADINGS: Record<Booking['status'], string> = {
  held: 'Pay to confirm your booking',
  confirmed: 'Booking confirmed',
  expired: 'This hold has ended',
  cancelled: 'This booking is cancelled',
}

function Outcome({ booking, payment }: { booking: Booking; payment: Payment | null }) {
  if (payment?.status === 'needs_review') {
    return (
      <div role="status">
        <p>
          We received a payment, but it could not confirm this booking. It has been recorded, and
          the SlotFlow team will check it. Please do not pay again.
        </p>
        <MyBookingsLink />
      </div>
    )
  }
  switch (booking.status) {
    case 'held':
      return <PayForHold booking={booking} />
    case 'confirmed':
      return (
        <div role="status">
          <p>Your payment was received and the time is yours.</p>
          <MyBookingsLink />
        </div>
      )
    case 'expired':
      return (
        <div role="status">
          <p>The time was not paid for before the hold ended, so others can book it again.</p>
          {payment?.status === 'open' && (
            <p>If you did pay, do not pay again. The payment will be recorded and checked.</p>
          )}
          <p>
            <Link to={`/resources/${booking.resource_id}`}>Choose a time again</Link>
          </p>
        </div>
      )
    case 'cancelled':
      return <MyBookingsLink />
  }
}

function MyBookingsLink() {
  return (
    <p>
      <Link to="/my-bookings">See your bookings</Link>
    </p>
  )
}

function PayForHold({ booking }: { booking: Booking }) {
  const queryClient = useQueryClient()
  const email = useSession().data?.email ?? ''
  const pay = useMutation({
    mutationFn: async () => {
      const checkout = await api.post<Checkout>(`/bookings/${booking.id}/payment`)
      return openCheckout(checkout, {
        description: `${booking.resource_name}, ${booking.venue_name}`,
        email,
      })
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['booking', booking.id] })
      void queryClient.invalidateQueries({ queryKey: ['payment', booking.id] })
    },
  })

  return (
    <>
      <HoldTimer booking={booking} />
      {pay.data === 'submitted' ? (
        <p role="status">
          Waiting for Razorpay to confirm your payment. This page updates by itself. Please do not
          pay again.
        </p>
      ) : (
        <>
          <div className="submit">
            <button type="button" disabled={pay.isPending} onClick={() => pay.mutate()}>
              {pay.isPending ? 'Please wait…' : `Pay ${formatPrice(booking.amount_paise)}`}
            </button>
            {pay.error && <p role="alert">{pay.error.message}</p>}
            {pay.data === 'closed' && (
              <p role="status">The payment window was closed. You can open it again.</p>
            )}
          </div>
          <p>Already paid? Wait a moment, this page updates by itself.</p>
        </>
      )}
    </>
  )
}

/** Only informs. It uses this computer's clock, so it never ends the hold by itself. */
function HoldTimer({ booking }: { booking: Booking }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1_000)
    return () => clearInterval(timer)
  }, [])
  const left = Date.parse(booking.expires_at) - now
  return (
    <p>
      Held for you until {formatTime(booking.expires_at, booking.timezone)}.{' '}
      <strong role="timer">
        {left > 0 ? `${formatRemaining(left)} left` : 'Checking whether the hold has ended…'}
      </strong>
    </p>
  )
}
