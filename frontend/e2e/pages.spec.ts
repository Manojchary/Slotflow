import { AxeBuilder } from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

import { ADMIN, createCourt, holdSlot, logIn, logInAsNewCustomer, OWNER, type Court } from './helpers'

interface View {
  path: string
  heading: string | RegExp
}

const publicViews = (court: Court): View[] => [
  { path: '/', heading: 'Find a venue' },
  { path: '/login', heading: 'Log in' },
  { path: '/register', heading: 'Create an account' },
  { path: `/venues/${court.venueId}`, heading: court.venueName },
  { path: court.path, heading: 'Court 1' },
  { path: '/no-such-page', heading: 'Page not found' },
]
const ownerViews = (court: Court): View[] => [
  { path: '/owner/dashboard', heading: 'Your venues' },
  { path: `/owner/venues/${court.venueId}`, heading: court.venueName },
  { path: `/owner/resources/${court.id}`, heading: 'Court 1' },
]
const adminViews: View[] = ['users', 'venues', 'payments'].map((view) => ({
  path: `/admin?view=${view}`,
  heading: 'Administration',
}))

async function open(page: Page, { path, heading }: View) {
  await page.goto(path)
  await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
  await expect(page.getByText('Loading…')).toHaveCount(0)
}

for (const width of [375, 768, 1440]) {
  test(`every page fits and is accessible at ${width}px, also after a reload`, async ({
    page,
    baseURL,
  }) => {
    test.setTimeout(120_000)
    await page.setViewportSize({ width, height: 900 })

    async function check(view: View) {
      await open(page, view)
      await page.reload()
      await expect(page.getByRole('heading', { name: view.heading, level: 1 })).toBeVisible()
      await expect(page.getByText('Loading…')).toHaveCount(0)
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      )
      expect(overflow, `${view.path} is too wide`).toBe(0)
      const { violations } = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'best-practice'])
        .analyze()
      const found = violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html ?? ''}`)
      expect(found, view.path).toEqual([])
      const name = view.path.replace(/\?.*=/, '-').replace(/[0-9a-f-]{36}/, 'id')
      await page.screenshot({
        path: `test-results/pages/${width}${name.replaceAll('/', '_')}.png`,
        fullPage: true,
      })
    }

    const court = await createCourt(baseURL)
    for (const view of publicViews(court)) {
      await check(view)
    }
    await logInAsNewCustomer(page)
    await holdSlot(page, court, /^9:00 am/)
    await check({
      path: new URL(page.url()).pathname,
      heading: 'Pay to confirm your booking',
    })
    await check({ path: '/my-bookings', heading: 'My bookings' })
    await logIn(page, OWNER)
    for (const view of ownerViews(court)) {
      await check(view)
    }
    await logIn(page, ADMIN)
    for (const view of adminViews) {
      await check(view)
    }
  })
}

test('protected pages ask for a login and then open', async ({ page }) => {
  for (const path of ['/my-bookings', '/checkout/unknown', '/owner/dashboard', '/admin']) {
    await open(page, { path, heading: 'Log in' })
  }
  await page.getByLabel('Email').fill(ADMIN)
  await page.getByLabel('Password').fill('e2e-only-password')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Administration' })).toBeVisible()
})

test('roles see only their own pages', async ({ page, baseURL }) => {
  const court = await createCourt(baseURL)
  await logInAsNewCustomer(page)
  await holdSlot(page, court, /^9:00 am/)
  const checkout = page.url()
  await open(page, { path: '/owner/dashboard', heading: 'Owners only' })
  await open(page, { path: '/admin', heading: 'Administrators only' })

  await logIn(page, OWNER)
  await open(page, { path: '/admin', heading: 'Administrators only' })
  await logInAsNewCustomer(page)
  await page.goto(checkout)
  await expect(page.getByRole('alert')).toContainText('Booking not found.')
})

test('a slot can be held with the keyboard alone', async ({ page, baseURL }) => {
  const court = await createCourt(baseURL)
  await logInAsNewCustomer(page)
  await page.goto(court.path)
  const first = page.getByRole('radio', { name: /^9:00 am/ })
  await expect(first).toBeVisible()
  for (let presses = 0; presses < 20; presses += 1) {
    if (await first.evaluate((element) => element === document.activeElement)) {
      break
    }
    await page.keyboard.press('Tab')
  }
  await expect(first).toBeFocused()
  await expect(first).toHaveCSS('outline-style', 'solid')

  await page.keyboard.press('ArrowDown')
  await expect(page.getByRole('radio', { name: /^10:00 am/ })).toBeChecked()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Hold this time' })).toBeFocused()
  await page.keyboard.press('Enter')

  await expect(page.getByRole('heading', { name: 'Pay to confirm your booking' })).toBeVisible()
  // The next Tab continues in the new page, not at the top of the site.
  await expect(page.getByRole('main')).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: /^Pay/ })).toBeFocused()
})
