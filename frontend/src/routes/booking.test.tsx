import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Booking, Payment } from '../api/types'
import { createQueryClient } from '../app/queryClient'
import { admin, customer, failure, serve } from '../test-server'
import { routes } from './routes'

const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString()

const held: Booking = {
  id: 'b1',
  status: 'held',
  amount_paise: 49950,
  expires_at: inMinutes(5),
  created_at: inMinutes(0),
  slot_id: 's1',
  starts_at: inMinutes(120),
  ends_at: inMinutes(180),
  resource_id: 'r1',
  resource_name: 'Court 1',
  venue_id: 'v1',
  venue_name: 'City Courts',
  timezone: 'Asia/Kolkata',
}
const resource = {
  id: 'r1',
  name: 'Court 1',
  duration_minutes: 60,
  capacity: 4,
  price_paise: 49950,
  venue: { id: 'v1', name: 'City Courts', address: 'MG Road', timezone: 'Asia/Kolkata' },
}
const slots = [
  { id: 's1', starts_at: '2026-01-05T03:30:00Z', ends_at: '2026-01-05T04:30:00Z' },
  { id: 's2', starts_at: '2026-01-05T04:30:00Z', ends_at: '2026-01-05T05:30:00Z' },
]
const ok = (body: unknown) => ({ status: 200, body })
const day = (available: typeof slots) =>
  ok({ timezone: 'Asia/Kolkata', date_from: '2026-01-05', date_to: '2026-01-05', slots: available })
const noPayment = failure(404, 'payment_not_found', 'No payment has been started.')

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('holding a slot', () => {
  it('repeats a lost attempt with the same key, and uses a new key for a new attempt', async () => {
    const keys: (string | undefined)[] = []
    const answers = [
      failure(503, 'unavailable', 'Please try again.'),
      failure(409, 'slot_unavailable', 'This time is no longer available.'),
      { status: 201, body: held },
    ]
    serve(customer, {
      'GET /resources/r1': ok(resource),
      'GET /resources/r1/availability': day(slots),
      'POST /bookings/holds': (_, headers) => {
        keys.push(headers['Idempotency-Key'])
        return answers.shift() ?? failure(500, 'unexpected', 'Unexpected request')
      },
      'GET /bookings/b1': ok(held),
      'GET /bookings/b1/payment': noPayment,
    })
    const router = renderAt('/resources/r1')
    const button = await screen.findByRole('button', { name: 'Hold this time' })
    expect(button).toBeDisabled()
    await userEvent.click(screen.getByRole('radio', { name: /9:00/ }))

    await userEvent.click(button)
    expect(await screen.findByRole('alert')).toHaveTextContent('Please try again.')
    expect(button).toHaveTextContent('Try again')
    await userEvent.click(button)
    expect(await screen.findByText('This time is no longer available.')).toBeInTheDocument()
    await userEvent.click(button)

    await waitFor(() => expect(router.state.location.pathname).toBe('/checkout/b1'))
    expect(keys[0]).toBeTruthy()
    expect(keys[1]).toBe(keys[0])
    expect(keys[2]).not.toBe(keys[0])
  })

  it('sends one request for a double click', async () => {
    const requests = serve(customer, {
      'GET /resources/r1': ok(resource),
      'GET /resources/r1/availability': day(slots),
      'POST /bookings/holds': { status: 201, body: held },
      'GET /bookings/b1': ok(held),
      'GET /bookings/b1/payment': noPayment,
    })
    renderAt('/resources/r1')
    await userEvent.click(await screen.findByRole('radio', { name: /9:00/ }))
    await userEvent.dblClick(screen.getByRole('button', { name: 'Hold this time' }))
    await screen.findByRole('heading', { name: 'Pay to confirm your booking' })
    expect(requests.filter((request) => request === 'POST /bookings/holds')).toHaveLength(1)
  })

  it('brings a visitor back to the same day after the login', async () => {
    serve(null, {
      'GET /resources/r1': ok(resource),
      'GET /resources/r1/availability': day(slots),
      'POST /auth/login': ok(customer),
    })
    const router = renderAt('/resources/r1?date=2026-01-06')
    const main = within(await screen.findByRole('main'))
    await userEvent.click(await main.findByRole('link', { name: 'Log in' }))
    await userEvent.type(await screen.findByLabelText('Email'), 'customer@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'correct horse battery')
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
    await screen.findByRole('heading', { name: 'Court 1' })
    expect(router.state.location.search).toBe('?date=2026-01-06')
  })
})

describe('checkout', () => {
  function stubRazorpay(finish: 'handler' | 'ondismiss') {
    const opened: unknown[] = []
    vi.stubGlobal(
      'Razorpay',
      class {
        constructor(
          private options: { handler: () => void; modal: { ondismiss: () => void } },
        ) {
          opened.push(options)
        }
        open() {
          if (finish === 'handler') {
            this.options.handler()
          } else {
            this.options.modal.ondismiss()
          }
        }
      },
    )
    return opened
  }
  const order = ok({
    key_id: 'rzp_test_x',
    order_id: 'order_1',
    amount_paise: 49950,
    currency: 'INR',
    expires_at: held.expires_at,
  })

  it('never shows "confirmed" because Razorpay Checkout finished', async () => {
    const opened = stubRazorpay('handler')
    let booking: Booking = held
    let payment: Payment | null = null
    serve(customer, {
      'GET /bookings/b1': () => ok(booking),
      'GET /bookings/b1/payment': () => (payment ? ok(payment) : noPayment),
      'POST /bookings/b1/payment': () => {
        payment = { status: 'open', amount_paise: 49950 }
        return order
      },
    })
    renderAt('/checkout/b1')
    expect(await screen.findByRole('timer')).toHaveTextContent(/^[45]:\d\d left$/)
    await userEvent.click(screen.getByRole('button', { name: 'Pay ₹499.50' }))

    expect(await screen.findByText(/Waiting for Razorpay to confirm/)).toBeInTheDocument()
    expect(screen.queryByText('Booking confirmed')).not.toBeInTheDocument()
    expect(opened[0]).toMatchObject({ key: 'rzp_test_x', order_id: 'order_1', amount: 49950 })

    // The webhook arrives. The next refresh finds out.
    booking = { ...held, status: 'confirmed' }
    payment = { status: 'paid', amount_paise: 49950 }
    expect(
      await screen.findByRole('heading', { name: 'Booking confirmed' }, { timeout: 5_000 }),
    ).toBeInTheDocument()
  }, 10_000)

  it('lets the customer open a closed payment window again', async () => {
    stubRazorpay('ondismiss')
    serve(customer, {
      'GET /bookings/b1': ok(held),
      'GET /bookings/b1/payment': noPayment,
      'POST /bookings/b1/payment': order,
    })
    renderAt('/checkout/b1')
    await userEvent.click(await screen.findByRole('button', { name: /^Pay/ }))
    expect(await screen.findByText(/The payment window was closed/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Pay/ })).toBeEnabled()
  })

  it('explains an ended hold and a payment that came too late', async () => {
    let payment: Payment = { status: 'open', amount_paise: 49950 }
    serve(customer, {
      'GET /bookings/b1': ok({ ...held, status: 'expired' }),
      'GET /bookings/b1/payment': () => ok(payment),
    })
    renderAt('/checkout/b1')
    expect(await screen.findByRole('heading', { name: 'This hold has ended' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Pay/ })).not.toBeInTheDocument()

    payment = { status: 'needs_review', amount_paise: 49950 }
    expect(
      await screen.findByText(/We received a payment/, undefined, { timeout: 5_000 }),
    ).toBeInTheDocument()
  }, 10_000)
})

describe('my bookings', () => {
  it('asks before cancelling and shows the new state', async () => {
    let booking: Booking = { ...held, status: 'confirmed' }
    const requests = serve(customer, {
      'GET /bookings/me': () => ok({ items: [booking], total: 1 }),
      'POST /bookings/b1/cancel': () => {
        booking = { ...booking, status: 'cancelled' }
        return ok(booking)
      },
    })
    renderAt('/my-bookings')
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel booking' }))
    expect(screen.getByText(/not refunded automatically/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Keep booking' }))
    expect(screen.getByRole('button', { name: 'Cancel booking' })).toHaveFocus()
    expect(requests).not.toContain('POST /bookings/b1/cancel')

    await userEvent.click(screen.getByRole('button', { name: 'Cancel booking' }))
    await userEvent.click(screen.getByRole('button', { name: 'Yes, cancel it' }))
    expect(await screen.findByRole('heading', { name: 'Cancelled' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel booking' })).not.toBeInTheDocument()
  })

  it('offers no cancellation after the start', async () => {
    const started = { ...held, status: 'confirmed', starts_at: inMinutes(-10) }
    serve(customer, { 'GET /bookings/me': ok({ items: [started], total: 1 }) })
    renderAt('/my-bookings')
    expect(await screen.findByRole('heading', { name: 'Confirmed' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel booking' })).not.toBeInTheDocument()
  })
})

describe('administration', () => {
  it('is closed to customers without asking for any data', async () => {
    const requests = serve(customer, {})
    renderAt('/admin')
    expect(await screen.findByRole('heading', { name: 'Administrators only' })).toBeInTheDocument()
    expect(requests).toEqual(['GET /auth/me'])
  })

  it('searches users and keeps the search on the next page', async () => {
    const requests = serve(admin, {
      'GET /admin/users': ok({
        items: [{ ...customer, is_active: true, created_at: inMinutes(0) }],
        total: 21,
      }),
    })
    renderAt('/admin')
    await userEvent.type(await screen.findByLabelText('Email contains'), 'cust')
    await userEvent.click(screen.getByRole('button', { name: 'Search' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Next' }))
    await waitFor(() =>
      expect(requests).toContain('GET /admin/users?limit=20&offset=20&email=cust'),
    )
  })
})
