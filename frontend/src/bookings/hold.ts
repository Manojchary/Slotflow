import { api, ApiError } from '../api/client'
import type { Booking } from '../api/types'

const FINAL_REFUSALS = [400, 403, 404, 409, 422]

/** True when the attempt is over. After any other failure the hold may exist. */
export function isFinalRefusal(error: unknown): boolean {
  return error instanceof ApiError && FINAL_REFUSALS.includes(error.status)
}

/**
 * Hold a slot. Each attempt has one idempotency key, which is kept until the server has given a
 * final answer. Trying again after a lost answer, even after a reload, then repeats the same
 * attempt instead of starting another one.
 */
export async function createHold(slotId: string): Promise<Booking> {
  const storageName = `slotflow:hold:${slotId}`
  const key = sessionStorage.getItem(storageName) ?? crypto.randomUUID()
  sessionStorage.setItem(storageName, key)
  try {
    const booking = await api.post<Booking>(
      '/bookings/holds',
      { slot_id: slotId },
      { 'Idempotency-Key': key },
    )
    sessionStorage.removeItem(storageName)
    return booking
  } catch (error) {
    if (isFinalRefusal(error)) {
      sessionStorage.removeItem(storageName)
    }
    throw error
  }
}
