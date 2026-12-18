import type { Checkout } from '../api/types'

const SCRIPT_URL = 'https://checkout.razorpay.com/v1/checkout.js'

interface RazorpayOptions {
  key: string
  order_id: string
  amount: number
  currency: string
  name: string
  description: string
  prefill: { email: string }
  timeout?: number
  handler: () => void
  modal: { ondismiss: () => void }
}

declare global {
  interface Window {
    Razorpay?: new (options: RazorpayOptions) => { open: () => void }
  }
}

/** Razorpay requires its script to come from its own server, so it is loaded when needed. */
function loadScript(): Promise<void> {
  if (window.Razorpay) {
    return Promise.resolve()
  }
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = SCRIPT_URL
    script.onload = () => resolve()
    script.onerror = () => {
      script.remove()
      reject(new Error('The payment window could not be loaded. Please try again.'))
    }
    document.head.append(script)
  })
}

/**
 * Open Razorpay Checkout and wait until it closes. "submitted" only means that the customer
 * finished there. It does not prove a payment, so the caller must ask the server.
 */
export async function openCheckout(
  checkout: Checkout,
  { description, email }: { description: string; email: string },
): Promise<'submitted' | 'closed'> {
  await loadScript()
  const { Razorpay } = window
  if (!Razorpay) {
    throw new Error('The payment window could not be loaded. Please try again.')
  }
  const secondsLeft = Math.floor((Date.parse(checkout.expires_at) - Date.now()) / 1000)
  return new Promise((resolve) => {
    new Razorpay({
      key: checkout.key_id,
      order_id: checkout.order_id,
      amount: checkout.amount_paise,
      currency: checkout.currency,
      name: 'SlotFlow',
      description,
      prefill: { email },
      // Close the window when the hold ends, unless this computer's clock is wrong.
      ...(secondsLeft > 0 && { timeout: secondsLeft }),
      handler: () => resolve('submitted'),
      modal: { ondismiss: () => resolve('closed') },
    }).open()
  })
}
