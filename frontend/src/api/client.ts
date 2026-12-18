export interface FieldProblem {
  field: string
  message: string
}

/** A failed request, with a message that is safe to show to the user. */
export class ApiError extends Error {
  constructor(
    /** 0 means that no answer arrived. */
    readonly status: number,
    readonly code: string,
    message: string,
    readonly fields: FieldProblem[] = [],
  ) {
    super(message)
  }
}

interface ErrorBody {
  error: { code: string; message: string; fields?: FieldProblem[] }
}

function isErrorBody(body: unknown): body is ErrorBody {
  return typeof body === 'object' && body !== null && 'error' in body
}

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  extraHeaders?: Record<string, string>,
): Promise<T> {
  // The server requires this header on changes. Other websites cannot send it.
  const headers: Record<string, string> = { 'X-SlotFlow-Request': '1', ...extraHeaders }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }

  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, { method, headers, body: JSON.stringify(body) })
  } catch {
    throw new ApiError(0, 'network', 'Could not reach the server. Check your connection.')
  }
  if (response.status === 204) {
    return undefined as T
  }

  const result: unknown = await response.json().catch(() => null)
  if (response.ok && result !== null) {
    return result as T
  }
  if (isErrorBody(result)) {
    const { code, message, fields } = result.error
    throw new ApiError(response.status, code, message, fields)
  }
  throw new ApiError(response.status, 'unknown', 'Something went wrong. Please try again.')
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown, headers?: Record<string, string>) =>
    request<T>('POST', path, body, headers),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
}
