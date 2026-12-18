import { expect, test } from '@playwright/test'

import {
  ADMIN,
  createCourt,
  finishCheckoutAtOnce,
  holdSlot,
  logIn,
  logInAsNewCustomer,
  PASSWORD,
  pay,
  sendWebhook,
} from './helpers'

test('a new customer registers, books, pays and cancels', async ({ page, baseURL }) => {
  const court = await createCourt(baseURL)
  await finishCheckoutAtOnce(page)

  await page.goto(court.path)
  await page.getByRole('main').getByRole('link', { name: 'create an account' }).click()
  await page.getByLabel('Email').fill(`${court.id}@example.com`)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Create account' }).click()

  // Back on the same day.
  await page.getByRole('radio', { name: /^10:00 am – 11:00 am/ }).check()
  await page.getByRole('button', { name: 'Hold this time' }).click()
  await expect(page.getByRole('timer')).toHaveText(/^[45]:\d\d left$/)

  const orderId = await pay(page)
  await expect(page.getByText(/Waiting for Razorpay to confirm/)).toBeVisible()
  // Two more refreshes pass. The browser's word alone must never confirm the booking.
  for (let refresh = 0; refresh < 2; refresh += 1) {
    await page.waitForResponse((response) => /\/bookings\/[^/]+$/.test(response.url()))
  }
  await expect(page.getByRole('heading', { name: 'Booking confirmed' })).toBeHidden()

  await sendWebhook(page, orderId)
  await expect(page.getByRole('heading', { name: 'Booking confirmed' })).toBeVisible()

  await page.getByRole('link', { name: 'See your bookings' }).click()
  await expect(page.getByRole('heading', { name: 'Confirmed' })).toBeVisible()
  await page.getByRole('button', { name: 'Cancel booking' }).click()
  await page.getByRole('button', { name: 'Yes, cancel it' }).click()
  await expect(page.getByRole('heading', { name: 'Cancelled' })).toBeVisible()

  await page.goto(court.path)
  await expect(page.getByRole('radio', { name: /^10:00 am/ })).toBeVisible()
})

test('only one of two customers gets a slot, and the other is told', async ({
  page,
  browser,
  baseURL,
}) => {
  const court = await createCourt(baseURL)
  await logInAsNewCustomer(page)
  await page.goto(court.path)
  await page.getByRole('radio', { name: /^9:00 am/ }).check()

  const other = await (await browser.newContext({ baseURL })).newPage()
  await logInAsNewCustomer(other)
  await holdSlot(other, court, /^9:00 am/)

  await page.getByRole('button', { name: 'Hold this time' }).click()
  await expect(page.getByText('This time is no longer available.')).toBeVisible()
  await expect(page.getByRole('radio', { name: /^9:00 am/ })).toBeHidden()
  await expect(page.getByRole('radio', { name: /^10:00 am/ })).toBeVisible()
})

test('a hold whose answer was lost is found again instead of made twice', async ({
  page,
  baseURL,
}) => {
  const court = await createCourt(baseURL)
  await logInAsNewCustomer(page)
  const keys: (string | undefined)[] = []
  await page.route('**/api/v1/bookings/holds', async (route) => {
    keys.push(route.request().headers()['idempotency-key'])
    if (keys.length === 1) {
      // The server creates the hold, but the browser never hears about it.
      await route.fetch()
      await route.abort()
    } else {
      await route.continue()
    }
  })
  await page.goto(court.path)
  await page.getByRole('radio', { name: /^9:00 am/ }).check()
  await page.getByRole('button', { name: 'Hold this time' }).click()
  await expect(page.getByText(/Could not reach the server/)).toBeVisible()
  // The customer's own hold takes the time off the list. Trying again must still work.
  await expect(page.getByRole('radio', { name: /^9:00 am/ })).toBeHidden()
  await page.getByRole('button', { name: 'Try again' }).click()

  await expect(page.getByRole('heading', { name: 'Pay to confirm your booking' })).toBeVisible()
  expect(keys).toHaveLength(2)
  expect(keys[1]).toBe(keys[0])
  await page.goto('/my-bookings')
  await expect(page.getByRole('link', { name: 'Continue to payment' })).toHaveCount(1)
})

test('a wrong payment is set aside, and administrators can see it', async ({ page, baseURL }) => {
  const court = await createCourt(baseURL)
  await finishCheckoutAtOnce(page)
  const email = await logInAsNewCustomer(page)
  await holdSlot(page, court, /^9:00 am/)
  const orderId = await pay(page)
  await sendWebhook(page, orderId, 100)
  await expect(page.getByText(/it could not confirm this booking/)).toBeVisible()

  await logIn(page, ADMIN)
  await page.goto('/admin?view=payments')
  const row = page.getByRole('row').filter({ hasText: email })
  await expect(row).toContainText('Wrong amount')
  await expect(row).toContainText('₹1.00')
})
