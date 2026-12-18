import { keepPreviousData, useQuery } from '@tanstack/react-query'
import type { FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'

import { api } from '../api/client'
import type { AdminUser, AdminVenue, Page, PaymentToReview } from '../api/types'
import { DataTable } from '../components/DataTable'
import { formText, TextField } from '../components/forms'
import { Pager, QueryState, usePageQuery } from '../components/QueryState'
import { ViewLinks } from '../components/ViewLinks'
import { formatLocalMoment, formatPrice } from '../format'

const VIEWS = { users: 'Users', venues: 'Venues', payments: 'Payments to review' }

export function AdminPage() {
  const [params] = useSearchParams()
  const requested = params.get('view')
  const view = requested === 'venues' || requested === 'payments' ? requested : 'users'
  return (
    <>
      <title>Administration · SlotFlow</title>
      <h1>Administration</h1>
      <ViewLinks
        label="Administration"
        links={Object.entries(VIEWS).map(([id, name]) => ({
          name,
          to: `?view=${id}`,
          current: id === view,
        }))}
      />
      <h2>{VIEWS[view]}</h2>
      {view === 'users' && <Users />}
      {view === 'venues' && <Venues />}
      {view === 'payments' && <Payments />}
    </>
  )
}

/** One page of an administrator list. `filter` is added to the request. */
function useAdminList<Item>(list: string, filter = '') {
  const { page, query } = usePageQuery()
  const result = useQuery({
    queryKey: ['admin', list, filter, page],
    queryFn: () => api.get<Page<Item>>(`/admin/${list}?${query}${filter}`),
    placeholderData: keepPreviousData,
  })
  return { page, result }
}

function Users() {
  const [params, setParams] = useSearchParams()
  const email = params.get('email') ?? ''
  const { page, result } = useAdminList<AdminUser>(
    'users',
    email && `&email=${encodeURIComponent(email)}`,
  )

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = formText(new FormData(event.currentTarget), 'email').trim()
    setParams({ view: 'users', ...(text && { email: text }) })
  }

  return (
    <>
      <form className="search" role="search" onSubmit={search}>
        <TextField
          key={email}
          label="Email contains"
          name="email"
          type="search"
          maxLength={254}
          defaultValue={email}
        />
        <button type="submit">Search</button>
      </form>
      <QueryState query={result}>
        {({ items, total }) => (
          <>
            {items.length === 0 ? (
              <p>No users match.</p>
            ) : (
              <DataTable
                label="Users"
                columns={['Email', 'Role', 'Account', 'Registered']}
                rows={items.map((user) => ({
                  key: user.id,
                  cells: [
                    user.email,
                    user.role,
                    user.is_active ? 'Active' : 'Deactivated',
                    formatLocalMoment(user.created_at),
                  ],
                }))}
              />
            )}
            <Pager page={page} total={total} />
          </>
        )}
      </QueryState>
    </>
  )
}

function Venues() {
  const { page, result } = useAdminList<AdminVenue>('venues')
  return (
    <QueryState query={result}>
      {({ items, total }) => (
        <>
          {items.length === 0 ? (
            <p>There are no venues yet.</p>
          ) : (
            <DataTable
              label="Venues"
              columns={['Venue', 'Address', 'Owner', 'Visibility']}
              rows={items.map((venue) => ({
                key: venue.id,
                cells: [
                  <Link to={`/owner/venues/${venue.id}`}>{venue.name}</Link>,
                  venue.address,
                  venue.owner_email,
                  venue.status === 'active' ? 'Visible' : 'Hidden',
                ],
              }))}
            />
          )}
          <Pager page={page} total={total} />
        </>
      )}
    </QueryState>
  )
}

const REASONS: Record<PaymentToReview['outcome'], string> = {
  late_payment: 'Arrived after the hold ended',
  amount_mismatch: 'Wrong amount',
  booking_mismatch: 'Belongs to another booking',
  extra_payment: 'Paid more than once',
  unknown_order: 'Unknown order',
}

function Payments() {
  const { page, result } = useAdminList<PaymentToReview>('payments-to-review')
  return (
    <>
      <p>
        These payments did not confirm a booking. Nothing is refunded automatically. Handle them in
        the Razorpay Dashboard.
      </p>
      <QueryState query={result}>
        {({ items, total }) => (
          <>
            {items.length === 0 ? (
              <p>No payments need a review.</p>
            ) : (
              <DataTable
                label="Payments to review"
                columns={['Received', 'Reason', 'Amount', 'Customer', 'Payment', 'Booking']}
                rows={items.map((payment) => ({
                  key: payment.id,
                  cells: [
                    formatLocalMoment(payment.received_at),
                    REASONS[payment.outcome],
                    formatAmount(payment),
                    payment.customer_email ?? 'Unknown',
                    payment.provider_payment_id ?? 'Unknown',
                    payment.booking_id ?? 'Unknown',
                  ],
                }))}
              />
            )}
            <Pager page={page} total={total} />
          </>
        )}
      </QueryState>
    </>
  )
}

function formatAmount({ amount_paise: amount, currency }: PaymentToReview): string {
  if (amount === null) {
    return 'Unknown'
  }
  // Other currencies divide differently, so show the raw number.
  return currency === 'INR' ? formatPrice(amount) : `${amount} (${currency ?? 'no currency'})`
}
