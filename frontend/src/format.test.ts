import { describe, expect, it } from 'vitest'

import { addDays, paiseToRupees, rupeesToPaise, todayIn } from './format'

describe('money', () => {
  it.each([
    ['499', 49900],
    ['499.5', 49950],
    [' 0.07 ', 7],
    ['1234567.89', 123456789],
  ])('reads %s', (text, paise) => {
    expect(rupeesToPaise(text)).toBe(paise)
  })

  it.each(['', 'free', '-1', '1.234', '1,000', '1e3'])('refuses "%s"', (text) => {
    expect(rupeesToPaise(text)).toBeNull()
  })

  it('writes amounts that can be read back', () => {
    expect(paiseToRupees(49905)).toBe('499.05')
    expect(rupeesToPaise(paiseToRupees(49905))).toBe(49905)
  })
})

describe('dates', () => {
  it("uses the venue's date, not the visitor's", () => {
    const moment = new Date('2026-01-04T20:00:00Z')
    expect(todayIn('Asia/Kolkata', moment)).toBe('2026-01-05')
    expect(todayIn('America/New_York', moment)).toBe('2026-01-04')
  })

  it('moves across month ends', () => {
    expect(addDays('2026-01-31', 1)).toBe('2026-02-01')
    expect(addDays('2026-03-01', -1)).toBe('2026-02-28')
  })
})
