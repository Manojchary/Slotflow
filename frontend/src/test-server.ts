import { vi } from 'vitest'

import type { User } from './api/types'

type Answer = { status: number; body?: unknown }
type Handler = Answer | ((body: unknown, headers: Record<string, string>) => Answer)

export const owner: User = { id: 'u1', email: 'owner@example.com', role: 'owner' }
export const admin: User = { id: 'u3', email: 'admin@example.com', role: 'admin' }
export const customer: User = { id: 'u2', email: 'customer@example.com', role: 'customer' }

export function failure(status: number, code: string, message: string, fields?: unknown): Answer {
  return { status, body: { error: { code, message, fields } } }
}

/**
 * Replace the API. Keys look like "GET /venues" and ignore the query string.
 * Returns the requests that were made, in order.
 */
export function serve(user: User | null, handlers: Record<string, Handler>): string[] {
  const requests: string[] = []
  const session: Handler = user
    ? { status: 200, body: user }
    : failure(401, 'not_authenticated', 'Please log in.')
  const all: Record<string, Handler> = { 'GET /auth/me': session, ...handlers }

  vi.stubGlobal('fetch', (url: string, init: RequestInit) => {
    const path = url.replace('/api/v1', '')
    const request = `${init.method} ${path}`
    requests.push(request)
    const handler = all[request.split('?')[0] ?? '']
    if (!handler) {
      return Promise.reject(new TypeError(`No answer prepared for ${request}`))
    }
    const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
    const answer = typeof handler === 'function' ? handler(body, init.headers as Record<string, string>) : handler
    return Promise.resolve(
      new Response(answer.status === 204 ? null : JSON.stringify(answer.body), {
        status: answer.status,
      }),
    )
  })
  return requests
}
