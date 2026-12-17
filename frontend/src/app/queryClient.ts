import { QueryCache, QueryClient } from '@tanstack/react-query'

import { ApiError } from '../api/client'
import { sessionKey } from '../auth/session'

export function createQueryClient(): QueryClient {
  const queryClient: QueryClient = new QueryClient({
    queryCache: new QueryCache({
      onError: (error) => {
        // The login ended while the page was open. Protected pages then ask for a new one.
        if (error instanceof ApiError && error.status === 401) {
          queryClient.setQueryData(sessionKey, null)
        }
      },
    }),
    defaultOptions: {
      queries: {
        // Repeating a request helps after a network or server failure, not after a refusal.
        retry: (failures, error) =>
          failures < 2 && error instanceof ApiError && (error.status === 0 || error.status >= 500),
      },
    },
  })
  return queryClient
}
