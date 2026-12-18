import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { api, ApiError } from '../api/client'
import type { User } from '../api/types'

export const sessionKey = ['session']

/** The logged-in user, or null. The login itself is in a cookie that scripts cannot read. */
export function useSession() {
  return useQuery({
    queryKey: sessionKey,
    queryFn: async () => {
      try {
        return await api.get<User>('/auth/me')
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          return null
        }
        throw error
      }
    },
    staleTime: 5 * 60_000,
  })
}

/** Switch to another user, or to nobody, and forget the previous user's private data. */
export function changeUser(queryClient: QueryClient, user: User | null) {
  queryClient.setQueryData(sessionKey, user)
  for (const name of ['owner', 'admin', 'bookings', 'booking', 'payment']) {
    queryClient.removeQueries({ queryKey: [name] })
  }
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.post('/auth/logout'),
    onSuccess: () => {
      changeUser(queryClient, null)
    },
  })
}

export function isAdmin(user: User | null | undefined): boolean {
  return user?.role === 'admin'
}

export function canManageVenues(user: User | null | undefined): boolean {
  return user?.role === 'owner' || user?.role === 'admin'
}
