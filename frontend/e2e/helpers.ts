import { createHmac, randomUUID } from 'node:crypto'

import { expect, request, type APIRequestContext, type Page } from '@playwright/test'

import { addDays, todayIn } from '../src/format'

// These accounts and the secret exist only in the test setup, see backend/tests/e2e_app.py.
export const PASSWORD = 'e2e-only-password'
export const OWNER = 'owner@example.com'
export const ADMIN = 'admin@example.com'
const WEBHOOK_SECRET = 'test-only-webhook-secret'

export const PRICE_PAISE = 49_950
const HEADERS = { 'X-SlotFlow-Request': '1' }

async function send<T>(
  api: APIRequestContext,
  method: 'POST' | 'PUT',
  path: string,
  data: object,
): Promise<T> {
  const response = await api.fetch(`/api/v1${path}`, { method, data, headers: HEADERS })
  expect(response.ok(), `${method} ${path}: ${response.status()}`).toBe(true)
  return (await response.json()) as T
}

/** Log this browser in without using the login page. */
export async function logIn(page: Page, email: string) {
  await send(page.request, 'POST', '/auth/login', { email, password: PASSWORD })
}

export async function logInAsNewCustomer(page: Page): Promise<string> {
  const email = `${randomUUID()}@example.com`
  await send(page.request, 'POST', '/auth/register', { email, password: PASSWORD })
  await logIn(page, email)
  return email
}

export interface Court {
  id: string
  venueId: string
  venueName: string
  /** Tomorrow at the venue, so that all its slots are still ahead. */
  path: string
}

/** A new court that is open from 9:00 to 12:00 every day, with one-hour slots. */
export async function createCourt(baseURL: string | undefined): Promise<Court> {
  const api = await request.newContext({ baseURL })
  await send(api, 'POST', '/auth/login', { email: OWNER, password: PASSWORD })
  const venueName = `Courts ${randomUUID().slice(0, 8)}`
  const timezone = 'Asia/Kolkata'
  const venue = await send<{ id: string }>(api, 'POST', '/owner/venues', {
    name: venueName,
    address: '12 MG Road, Bengaluru',
    timezone,
  })
  const court = await send<{ id: string }>(api, 'POST', `/venues/${venue.id}/resources`, {
    name: 'Court 1',
    duration_minutes: 60,
    capacity: 4,
    price_paise: PRICE_PAISE,
  })
  await send(api, 'PUT', `/owner/resources/${court.id}/opening-hours`, {
    periods: [0, 1, 2, 3, 4, 5, 6].map((weekday) => ({
      weekday,
      opens_at: '09:00',
      closes_at: '12:00',
    })),
  })
  await api.dispose()
  const tomorrow = addDays(todayIn(timezone), 1)
  return {
    id: court.id,
    venueId: venue.id,
    venueName,
    path: `/resources/${court.id}?date=${tomorrow}`,
  }
}

export async function holdSlot(page: Page, court: Court, time: RegExp) {
  await page.goto(court.path)
  await page.getByRole('radio', { name: time }).check()
  await page.getByRole('button', { name: 'Hold this time' }).click()
  await expect(page.getByRole('heading', { name: 'Pay to confirm your booking' })).toBeVisible()
}

/** Replace Razorpay's window with one where the customer finishes at once. */
export async function finishCheckoutAtOnce(page: Page) {
  await page.route('https://checkout.razorpay.com/**', (route) =>
    route.fulfill({
      contentType: 'text/javascript',
      body: `window.Razorpay = class {
        constructor(options) { this.options = options }
        open() { this.options.handler({ razorpay_payment_id: 'pay_claimed_by_browser' }) }
      }`,
    }),
  )
}

/** Press the pay button and return the order that the server created. */
export async function pay(page: Page): Promise<string> {
  const answer = page.waitForResponse(
    (response) => response.url().endsWith('/payment') && response.request().method() === 'POST',
  )
  await page.getByRole('button', { name: 'Pay ₹499.50' }).click()
  return ((await (await answer).json()) as { order_id: string }).order_id
}

/** What Razorpay sends to the server after it has collected a payment. */
export async function sendWebhook(page: Page, orderId: string, amount = PRICE_PAISE) {
  const body = JSON.stringify({
    event: 'payment.captured',
    payload: {
      payment: {
        entity: {
          id: `pay_${randomUUID()}`,
          order_id: orderId,
          amount,
          currency: 'INR',
          status: 'captured',
        },
      },
    },
  })
  const response = await page.request.post('/api/v1/payments/webhooks/razorpay', {
    data: Buffer.from(body),
    headers: {
      'Content-Type': 'application/json',
      'X-Razorpay-Event-Id': randomUUID(),
      'X-Razorpay-Signature': createHmac('sha256', WEBHOOK_SECRET).update(body).digest('hex'),
    },
  })
  expect(response.status()).toBe(200)
}
