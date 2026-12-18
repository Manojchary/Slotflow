import { randomUUID } from 'node:crypto'

import { expect, test } from '@playwright/test'

import { createCourt, holdSlot, logIn, logInAsNewCustomer, OWNER } from './helpers'

test('an owner sets up a venue that customers can then see', async ({ page }) => {
  const name = `Studio ${randomUUID().slice(0, 8)}`
  await logIn(page, OWNER)
  await page.goto('/owner/dashboard')
  await page.getByLabel('Name').fill(name)
  await page.getByLabel('Address').fill('1 Park Street')
  await page.getByRole('button', { name: 'Add venue' }).click()
  await expect(page.getByRole('heading', { name, level: 1 })).toBeVisible()

  const form = page.locator('section', { hasText: 'Add a court, room or desk' })
  await form.getByLabel('Name').fill('Room A')
  await form.getByLabel('Price per slot in rupees').fill('499.50')
  await form.getByRole('button', { name: 'Add and set opening hours' }).click()

  await page.getByRole('button', { name: 'Add Monday hours' }).click()
  await page.getByRole('button', { name: 'Copy Monday to every day' }).click()
  await page.getByRole('button', { name: 'Save opening hours' }).click()
  await expect(page.getByText(/^Saved\./)).toBeVisible()

  await page.getByRole('link', { name: 'See the customer page' }).click()
  await page.getByRole('button', { name: 'Next day' }).click()
  await expect(page.getByRole('radio')).toHaveCount(8)
})

test('an owner sees who has booked', async ({ page, baseURL }) => {
  const court = await createCourt(baseURL)
  const email = await logInAsNewCustomer(page)
  await holdSlot(page, court, /^11:00 am/)

  await logIn(page, OWNER)
  await page.goto(`/owner/venues/${court.venueId}`)
  const row = page.getByRole('row').filter({ hasText: email })
  await expect(row).toContainText('Waiting for payment')
  await page.getByRole('link', { name: 'Past' }).click()
  await expect(page.getByText('There are no past bookings.')).toBeVisible()
})
