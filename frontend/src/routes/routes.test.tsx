import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { OwnerResourceDetail, OwnerVenue } from '../api/types'
import { createQueryClient } from '../app/queryClient'
import { addDays, todayIn } from '../format'
import { customer, failure, owner, serve } from '../test-server'
import { routes } from './routes'

const venue: OwnerVenue = {
  id: 'v1',
  name: 'City Courts',
  address: '12 MG Road',
  timezone: 'Asia/Kolkata',
  status: 'active',
}
const resource: OwnerResourceDetail = {
  id: 'r1',
  name: 'Court 1',
  duration_minutes: 60,
  capacity: 4,
  price_paise: 49950,
  status: 'active',
  venue,
  opening_hours: [],
}

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('browsing', () => {
  it('lists venues without a login', async () => {
    serve(null, { 'GET /venues': { status: 200, body: { items: [venue], total: 1 } } })
    renderAt('/')
    expect(await screen.findByRole('link', { name: 'City Courts' })).toHaveAttribute(
      'href',
      '/venues/v1',
    )
    expect(screen.getByRole('link', { name: 'Log in' })).toBeInTheDocument()
  })

  it('says so when there are no venues', async () => {
    serve(null, { 'GET /venues': { status: 200, body: { items: [], total: 0 } } })
    renderAt('/')
    expect(await screen.findByText('There are no venues here yet.')).toBeInTheDocument()
  })

  it('moves between pages of venues', async () => {
    const requests = serve(null, {
      'GET /venues': { status: 200, body: { items: [venue], total: 21 } },
    })
    const router = renderAt('/')
    await userEvent.click(await screen.findByRole('button', { name: 'Next' }))
    await waitFor(() => expect(requests).toContain('GET /venues?limit=20&offset=20'))
    expect(router.state.location.search).toBe('?page=2')
  })

  it('explains a refused request without offering a useless retry', async () => {
    serve(null, { 'GET /venues/v9': failure(404, 'venue_not_found', 'Venue not found.') })
    renderAt('/venues/v9')
    expect(await screen.findByRole('alert')).toHaveTextContent('Venue not found.')
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument()
  })

  it('shows slots in the venue time zone and moves to the next day', async () => {
    const requests = serve(null, {
      'GET /resources/r1': { status: 200, body: resource },
      'GET /resources/r1/availability': {
        status: 200,
        body: {
          timezone: 'Asia/Kolkata',
          date_from: '2026-01-05',
          date_to: '2026-01-05',
          slots: [{ id: 's1', starts_at: '2026-01-05T03:30:00Z', ends_at: '2026-01-05T04:30:00Z' }],
        },
      },
    })
    renderAt('/resources/r1')
    const slot = await screen.findByText(/9:00.*10:00/)
    expect(slot).toHaveTextContent(/am/i)
    expect(screen.queryByRole('button', { name: 'Hold this time' })).not.toBeInTheDocument()
    expect(screen.getByText(/₹499\.50 for 60 minutes/)).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    const tomorrow = addDays(todayIn('Asia/Kolkata'), 1)
    await waitFor(() =>
      expect(requests).toContain(`GET /resources/r1/availability?date_from=${tomorrow}`),
    )
  })

  it('shows a not-found page with a way back for unknown addresses', async () => {
    serve(null, {})
    renderAt('/does-not-exist')
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go to the home page' })).toHaveAttribute('href', '/')
  })
})

describe('login', () => {
  it('returns an owner to the page they asked for', async () => {
    const received: unknown[] = []
    serve(null, {
      'POST /auth/login': (body) => {
        received.push(body)
        return { status: 200, body: owner }
      },
      'GET /owner/venues': { status: 200, body: { items: [venue], total: 1 } },
      'GET /timezones': { status: 200, body: ['Asia/Kolkata', 'UTC'] },
    })
    const router = renderAt('/owner/dashboard')
    await userEvent.type(await screen.findByLabelText('Email'), 'owner@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'correct horse battery')
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))

    expect(await screen.findByRole('heading', { name: 'Your venues' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/owner/dashboard')
    expect(received).toEqual([{ email: 'owner@example.com', password: 'correct horse battery' }])
  })

  it('shows why a login failed', async () => {
    serve(null, {
      'POST /auth/login': failure(401, 'invalid_credentials', 'Email or password is incorrect.'),
    })
    renderAt('/login')
    await userEvent.type(await screen.findByLabelText('Email'), 'owner@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'wrong')
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Email or password is incorrect.')
  })

  it('keeps customers out of the owner pages', async () => {
    const requests = serve(customer, {})
    renderAt('/owner/dashboard')
    expect(await screen.findByRole('heading', { name: 'Owners only' })).toBeInTheDocument()
    expect(requests).toEqual(['GET /auth/me'])
  })

  it('asks for a new login when the old one has ended', async () => {
    serve(owner, {
      'GET /owner/venues': failure(401, 'not_authenticated', 'Please log in.'),
      'GET /timezones': { status: 200, body: ['Asia/Kolkata'] },
    })
    renderAt('/owner/dashboard')
    expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()
  })
})

describe('venue management', () => {
  it('sends the price in paise and points out a bad field', async () => {
    const received: unknown[] = []
    serve(owner, {
      'GET /owner/venues/v1': { status: 200, body: { venue, resources: [] } },
      'GET /owner/venues/v1/bookings': { status: 200, body: { items: [], total: 0 } },
      'POST /venues/v1/resources': (body) => {
        received.push(body)
        return failure(422, 'invalid_input', 'Some values are not valid.', [
          { field: 'capacity', message: 'Too large.' },
        ])
      },
    })
    renderAt('/owner/venues/v1')
    const heading = await screen.findByRole('heading', { name: 'Add a court, room or desk' })
    const form = within(heading.parentElement as HTMLElement)
    await userEvent.type(form.getByLabelText('Name'), 'Court 1')
    const price = form.getByLabelText('Price per slot in rupees')
    const add = form.getByRole('button', { name: 'Add and set opening hours' })

    await userEvent.type(price, 'free')
    await userEvent.click(add)
    expect(form.getByRole('alert')).toHaveTextContent('Enter a price such as 499')
    expect(received).toEqual([])

    await userEvent.clear(price)
    await userEvent.type(price, '499.5')
    await userEvent.click(add)
    expect(await form.findByText('Too large.')).toBeInTheDocument()
    expect(form.getByLabelText('Capacity')).toBeInvalid()
    expect(received).toEqual([
      { name: 'Court 1', duration_minutes: 60, capacity: 1, price_paise: 49950 },
    ])
  })

  it('copies opening hours to the whole week and saves them', async () => {
    const received: unknown[] = []
    serve(owner, {
      'GET /owner/resources/r1': { status: 200, body: resource },
      'PUT /owner/resources/r1/opening-hours': (body) => {
        received.push(body)
        return { status: 200, body: resource }
      },
    })
    renderAt('/owner/resources/r1')
    await userEvent.click(await screen.findByRole('button', { name: 'Add Monday hours' }))
    await userEvent.click(screen.getByRole('button', { name: 'Copy Monday to every day' }))
    await userEvent.click(screen.getByRole('button', { name: 'Remove Sunday hours' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save opening hours' }))

    expect(await screen.findByText(/^Saved\./)).toBeInTheDocument()
    expect(received).toEqual([
      {
        periods: [0, 1, 2, 3, 4, 5].map((weekday) => ({
          weekday,
          opens_at: '09:00',
          closes_at: '17:00',
        })),
      },
    ])
  })
})
